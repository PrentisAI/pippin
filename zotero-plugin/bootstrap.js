/* Pippin for Zotero 7: a bootstrapped plugin. The work is in pippin.js. */
var Pippin;

function install() {}

async function startup({ id, version, rootURI }) {
  await Zotero.initializationPromise;
  Services.scriptloader.loadSubScript(rootURI + "pippin.js");
  Pippin.init({ id, version, rootURI });
  Zotero.PreferencePanes.register({ pluginID: id, src: rootURI + "prefs.xhtml", label: "Pippin", image: rootURI + "icons/20.png" });
  for (const win of Zotero.getMainWindows()) Pippin.addToWindow(win);
}

function onMainWindowLoad({ window }) { Pippin && Pippin.addToWindow(window); }
function onMainWindowUnload({ window }) { Pippin && Pippin.removeFromWindow(window); }

function shutdown() {
  if (Pippin) Pippin.shutdown();
  Pippin = undefined;
}

function uninstall() {}
