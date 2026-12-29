// Inside Home Assistant this page is a frame under its header. iOS reports the notch and the home indicator for the whole
// screen all the same, and Home Assistant ends the frame above the home indicator. So the page asks for the full height
// ("handleSafeArea") and gets the measures. A Home Assistant that does not know this keeps its own space at the edges.

const SIDES = ["top", "right", "bottom", "left"];
const sheet = new CSSStyleSheet();

function apply(insets) {
  sheet.replaceSync(":root { " + SIDES.map(s => "--" + s + ": " + insets[s] + "px;").join(" ") + " }");
}

// Home Assistant's header above the frame already keeps clear of the notch.
function above(narrow) {
  try {
    return window.frameElement.getBoundingClientRect().top;
  } catch (e) {
    return narrow ? Infinity : 0;  // the frame is out of reach: a narrow window has the header
  }
}

function heard(e) {
  if (e.source !== window.parent || !e.data || e.data.type !== "home-assistant/properties") return;
  const given = e.data.safeAreaInsets;
  if (!given) return;
  const insets = Object.fromEntries(SIDES.map(s => [s, Math.max(0, parseFloat(given[s]) || 0)]));
  insets.top = Math.max(0, insets.top - Math.max(0, above(e.data.narrow)));
  apply(insets);
}

// The older pages (setup.js, map.js) give the space back: they do not keep clear of the edges themselves.
const ask = () => window.parent.postMessage({type: "home-assistant/subscribe-properties", handleSafeArea: true}, "*");

export function setup() {
  if (window.parent === window) return;
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  apply({top: 0, right: 0, bottom: 0, left: 0});
  window.addEventListener("message", heard);
  window.addEventListener("pageshow", e => e.persisted && ask());
  ask();
}
