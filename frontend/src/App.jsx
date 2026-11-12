import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import TopNav from "./components/TopNav.jsx";
import Overview from "./pages/Overview.jsx";
import Workspace from "./pages/Workspace.jsx";
import Evaluation from "./pages/Evaluation.jsx";
import Security from "./pages/Security.jsx";
import Architecture from "./pages/Architecture.jsx";

const ROUTES = ["overview", "workspace", "evaluation", "security", "architecture"];

function currentRoute() {
  const r = window.location.hash.replace("#/", "").split("?")[0];
  return ROUTES.includes(r) ? r : "overview";
}

export default function App() {
  const [route, setRoute] = useState(currentRoute());
  const [tenants, setTenants] = useState([]);
  const [tenantId, setTenantId] = useState(() => localStorageGet("findoc.tenant") || "atlas-fund");
  const [health, setHealth] = useState(null);
  const [pendingQuestion, setPendingQuestion] = useState(null);

  useEffect(() => {
    const onHash = () => setRoute(currentRoute());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.tenants().then(setTenants).catch(() => setTenants([]));
    api.health().then(setHealth).catch(() => setHealth(null));
  }, []);

  const tenant = tenants.find((t) => t.id === tenantId) || tenants[0];

  const changeTenant = (id) => {
    setTenantId(id);
    localStorageSet("findoc.tenant", id);
  };

  const navigate = useCallback((r) => {
    window.location.hash = `#/${r}`;
  }, []);

  const askFromAnywhere = (q) => {
    setPendingQuestion({ q, at: Date.now() });
    navigate("workspace");
  };

  return (
    <div className="shell">
      <TopNav route={route} navigate={navigate} tenants={tenants} tenant={tenant} onTenant={changeTenant} health={health} />
      <main>
        {route === "overview" && <Overview tenant={tenant} health={health} onAsk={askFromAnywhere} navigate={navigate} />}
        {route === "workspace" && tenant && (
          <Workspace key={tenant.id} tenant={tenant} pendingQuestion={pendingQuestion} clearPending={() => setPendingQuestion(null)} />
        )}
        {route === "evaluation" && <Evaluation />}
        {route === "security" && <Security tenants={tenants} tenant={tenant} onTenant={changeTenant} health={health} />}
        {route === "architecture" && <Architecture health={health} />}
      </main>
    </div>
  );
}

function localStorageGet(k) {
  try {
    return window.localStorage.getItem(k);
  } catch {
    return null;
  }
}
function localStorageSet(k, v) {
  try {
    window.localStorage.setItem(k, v);
  } catch {
    /* storage unavailable */
  }
}
