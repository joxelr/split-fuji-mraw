// Runs Python in the browser (Pyodide) and splits the file there. It runs in a worker so that the page stays
// responsive. All the knowledge of the file format is in the Python package; this only passes data back and forth.
// A module worker, because Pyodide does not run in a classic one. Pyodide comes from this site;
// tools/build_web.sh downloads it.
import { loadPyodide } from './pyodide/pyodide.mjs';

async function start() {
  const pyodide = await loadPyodide({ indexURL: new URL('pyodide/', self.location.href).href });
  const [wheel, glue] = await Promise.all([
    fetch('split_fuji_mraw.whl').then((response) => response.arrayBuffer()),
    fetch('web_split.py').then((response) => response.text()),
  ]);
  pyodide.unpackArchive(wheel, 'wheel'); // installs the package, as pip would
  pyodide.FS.writeFile('web_split.py', glue); // the current folder is on Python's path
  const splitUpload = pyodide.pyimport('web_split').split_js_upload;
  postMessage({ type: 'ready' });
  return splitUpload;
}

const ready = start();
ready.catch((error) => postMessage({ type: 'failure', message: `Could not start Python: ${error}` }));

onmessage = async ({ data: { name, buffer } }) => {
  try {
    const splitUpload = await ready;
    postMessage({ type: 'status', text: `Splitting ${name}…` });
    const proxy = splitUpload(name, new Uint8Array(buffer));
    const result = proxy.toJs({ dict_converter: Object.fromEntries });
    proxy.destroy();
    // Moving the buffers to the page, instead of copying them
    const buffers = result.files.map((file) => file.data.buffer);
    if (result.preview) buffers.push(result.preview.buffer);
    postMessage({ type: 'result', name, result }, buffers);
  } catch (error) {
    postMessage({ type: 'failure', message: String(error) });
  }
};
