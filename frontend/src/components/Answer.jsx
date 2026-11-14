// Renders an answer: paragraphs, bullet lists and markdown tables, with
// clickable [S#] citation pills and unsupported claims underlined.
const CITE_SPLIT = /(\[S\d+\])/g;
const SENTENCE_SPLIT = /(?<=[.!?])\s+(?=[A-Z(])/;

function Inline({ text, onCite, activeLabel, labels }) {
  const parts = text.split(CITE_SPLIT).filter(Boolean);
  return parts.map((part, i) => {
    const m = part.match(/^\[S(\d+)\]$/);
    if (m) {
      const label = `S${m[1]}`;
      if (!labels.has(label)) return null;
      return (
        <button key={i} className={`cite ${activeLabel === label ? "on" : ""}`} onClick={() => onCite(label)} title="Show source">
          {label}
        </button>
      );
    }
    return <Bold key={i} text={part} />;
  });
}

function Bold({ text }) {
  const segs = text.split(/(\*\*[^*]+\*\*)/g);
  return segs.map((s, i) => (s.startsWith("**") && s.endsWith("**") ? <strong key={i}>{s.slice(2, -2)}</strong> : <span key={i}>{s}</span>));
}

function Claim({ text, unsupported, ...rest }) {
  const reason = unsupported.get(text.trim());
  const content = <Inline text={text} {...rest} />;
  return reason ? (
    <span className="unsupported" title={`Not verified: ${reason}`}>
      {content}
    </span>
  ) : (
    content
  );
}

function blocks(answer) {
  const out = [];
  for (const raw of answer.split("\n")) {
    const line = raw.trim();
    if (!line) {
      out.push({ type: "break" });
      continue;
    }
    const last = out[out.length - 1];
    if (line.startsWith("|")) {
      if (/^\|?[\s:|-]+\|?$/.test(line)) continue; // separator row
      const cells = line.replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      if (last?.type === "table") last.rows.push({ cells, raw: line });
      else out.push({ type: "table", header: cells, rows: [] });
    } else if (/^([-*•]|\d+\.)\s+/.test(line)) {
      const item = line.replace(/^([-*•]|\d+\.)\s+/, "");
      if (last?.type === "list") last.items.push(item);
      else out.push({ type: "list", items: [item] });
    } else if (last?.type === "para") {
      last.text += " " + line;
    } else {
      out.push({ type: "para", text: line });
    }
  }
  return out.filter((b) => b.type !== "break");
}

export default function Answer({ answer, citations, verification, activeLabel, onCite }) {
  const labels = new Set((citations || []).map((c) => c.label));
  const unsupported = new Map(
    (verification?.claims || []).filter((c) => !c.supported).map((c) => [c.claim.trim(), c.reason || "unsupported"])
  );
  const props = { onCite, activeLabel, labels, unsupported };

  return (
    <div className="answer">
      {blocks(answer).map((b, i) => {
        if (b.type === "table") {
          return (
            <table key={i}>
              <thead>
                <tr>
                  {b.header.map((h, j) => (
                    <th key={j}>
                      <Inline text={h} {...props} />
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((r, j) => (
                  <tr key={j} className={unsupported.has(r.raw.trim()) ? "unsupported" : ""}>
                    {r.cells.map((c, k) => (
                      <td key={k}>
                        <Inline text={c} {...props} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          );
        }
        if (b.type === "list") {
          return (
            <ul key={i}>
              {b.items.map((it, j) => (
                <li key={j}>
                  <Claim text={it} {...props} />
                </li>
              ))}
            </ul>
          );
        }
        return (
          <p key={i}>
            {b.text.split(SENTENCE_SPLIT).map((s, j) => (
              <span key={j}>
                <Claim text={s} {...props} />{" "}
              </span>
            ))}
          </p>
        );
      })}
    </div>
  );
}
