// The page: the robots and their connection. Everything for daily use is in the MOVA Cockpit integration.
import {setupUi} from "./ui.js";
import * as robots from "./robots.js";
import * as frame from "./frame.js";

frame.setup();
document.addEventListener("DOMContentLoaded", () => {
  setupUi();
  robots.open();
});
