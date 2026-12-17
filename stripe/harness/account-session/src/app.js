import { loadConnectAndInitialize } from "@stripe/connect-js";

const status = document.querySelector("#status");
const diagnostics = document.querySelector("#diagnostics");
const log = (message) => {
  console.log(`[account-session] ${message}`);
  status.textContent = message;
  const line = document.createElement("div");
  line.textContent = message;
  diagnostics.appendChild(line);
};

const errorMessage = (error) => error instanceof Error ? error.message : String(error);

const fetchClientSecret = async () => {
  try {
    const response = await fetch("/account-session", { method: "POST" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const payload = await response.json();
    if (typeof payload.client_secret !== "string" || !payload.client_secret) {
      throw new Error("client secret missing");
    }
    log("client-secret fetch succeeded");
    return payload.client_secret;
  } catch (error) {
    log(`client-secret fetch failed: ${errorMessage(error)}`);
    throw error;
  }
};

const start = async () => {
  const configResponse = await fetch("/config");
  if (!configResponse.ok) throw new Error(`configuration HTTP ${configResponse.status}`);
  const { publishableKey } = await configResponse.json();
  const stripeConnectInstance = loadConnectAndInitialize({
    publishableKey,
    fetchClientSecret,
  });
  log("Connect.js initialized");

  const balances = stripeConnectInstance.create("balances");
  if (!balances) throw new Error("balances component creation returned no element");
  log("balances component created");

  if (typeof balances.setOnLoaderStart === "function") {
    balances.setOnLoaderStart(({ elementTagName }) => {
      log("component loader started: " + elementTagName);
    });
  }
  if (typeof balances.setOnLoadError === "function") {
    balances.setOnLoadError(({ error, elementTagName }) => {
      log("component load error: " + elementTagName + " (" + (error?.type ?? "unknown") + ")");
    });
  }

  const container = document.querySelector("#balances");
  if (!container) throw new Error("balances container missing");
  container.appendChild(balances);
  log("balances component mounted: " + (balances.isConnected ? "yes" : "no"));
};

start().catch((error) => {
  log(`initialization failed: ${error.message}`);
});
