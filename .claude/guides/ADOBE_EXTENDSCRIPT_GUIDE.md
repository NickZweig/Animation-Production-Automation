# Automating Adobe Apps (ExtendScript via osascript) — Build Guide & Gotchas

How to drive Adobe host apps (Photoshop, After Effects, and siblings) from an
external program on **macOS**, distilled from a working build. Drop into a chat
as context. Samples are Python, but the mechanism is `osascript` + ExtendScript
so any language that can shell out works.

---

## 0. Mental model

- Adobe host apps run **ExtendScript** (`.jsx`, ES3-ish JavaScript with a DOM
  per app). You cannot call their APIs directly from Python.
- The bridge: **generate a `.jsx` as text**, inject your values safely, write it
  to a temp file, and run it via **`osascript`** (AppleScript) targeting the app
  by name (e.g. `"Adobe Photoshop 2026"`).
- Recorded **Actions** (Photoshop) aren't scripts — trigger them from JSX with
  `app.doAction(name, set)`.

---

## 1. Inject values safely with json.dumps

Never string-concat paths/arrays into JSX. `json.dumps` produces valid JS string
and array literals (handles quotes, backslashes, unicode):

```python
def js_string(v):  return json.dumps(v)          # "…"  -> a JS string literal
def js_array(vs):  return json.dumps(list(vs))   # [...] -> a JS array literal

script = TEMPLATE.replace("__FRAMES__", js_array(paths)) \
                 .replace("__OUT__", js_string(str(out_path)))
```

---

## 2. Photoshop: pass the script as TEXT, read it OUTSIDE the `tell` block

This is the #1 time-sink. Passing a file object to `do javascript` from a temp
dir fails (`-1728 "Can't get … of «script»"` or "Can't get file …"). What works
is reading the file into **text** in Standard-Additions scope (outside `tell`)
and passing the text:

```applescript
set jsxText to (read (POSIX file "/path/to.jsx") as «class utf8»)
tell application "Adobe Photoshop 2026"
    activate
    do javascript jsxText
end tell
```

Photoshop's `do javascript` **returns the script's last expression** as a string
on stdout — so end your JSX with a value like `"OK:" + outPath` and read it back
directly.

```python
subprocess.run(["osascript", "-e", applescript], capture_output=True, text=True)
```

### Running a recorded Action per layer (reusable pattern)
The action acts on the **active** layer, so select each explicitly first. Select
by 1-based index via a low-level ActionReference (works regardless of names):

```javascript
function selectLayerByIndex(i){
  var d=new ActionDescriptor(), r=new ActionReference();
  r.putIndex(charIDToTypeID("Lyr "), i);
  d.putReference(charIDToTypeID("null"), r);
  d.putBoolean(charIDToTypeID("MkVs"), false);
  executeAction(charIDToTypeID("slct"), d, DialogModes.NO);
}
for (var i = doc.layers.length; i >= 1; i--) { selectLayerByIndex(i); app.doAction(NAME, SET); }
```

Set `app.displayDialogs = DialogModes.NO;` at the top to run unattended, and
verify the action set is loaded first (see §5).

---

## 3. After Effects: three separate traps

### 3a. It's racy on cold launch (`-609 "Connection is invalid"`)
Scripting AE while it's still launching throws `-609`. Launch it and **poll a
trivial script until it answers** before sending the real one:

```python
subprocess.run(["open", "-a", app_name])
probe = f'tell application "{app_name}" to DoScript "1"'
# retry osascript(probe) every ~2s until returncode == 0 (with a timeout)
```

### 3b. `DoScriptFile` returns a status code, NOT your script's result
It returns `0`, not the JSX's return value. To get data back, have the JSX
**write a report to a file** you pass in, then read that file in Python:

```javascript
var rf = new File(RESULT_FILE); rf.encoding = "UTF-8";
rf.open("w"); rf.write(report.join("\n")); rf.close();
```

```python
# after DoScriptFile returns:
return Path(result_file).read_text(encoding="utf-8") if Path(result_file).exists() else "(no result)"
```

### 3c. Opening a project can prompt "save changes?"
Pre-empt the modal by closing the current project without saving first:

```javascript
if (app.project) { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); }
app.open(new File(TEMPLATE));
```

### AE item/folder lookup
`app.project.items` is a **flat** list of *every* item. For true top-level use
`app.project.rootFolder.items`, and recurse via `folder.items` for children:

```javascript
function findFolder(path){
  var parts = path.split("/"), cur = null;
  for (var p=0; p<parts.length; p++){
    var col = (cur === null) ? app.project.rootFolder.items : cur.items, found=null;
    for (var i=1;i<=col.length;i++){ var it=col[i];
      if (it instanceof FolderItem && it.name===parts[p]){ found=it; break; } }
    if (found===null) return null; cur=found;
  }
  return cur;
}
```

---

## 4. Import behavior worth knowing (AE)

- `app.project.importFile(new ImportOptions(new File(path)))` imports footage.
- To import a layered file as separate editable layers, set
  `io.importAs = ImportAsType.COMP` (guard with `io.canImportAs(...)`). As
  *footage* it comes in **flattened** — a real decision point, confirm which the
  user wants.
- Set `item.parentFolder = findFolder("Bin/Subbin")` to file it into a bin.

---

## 5. Probe first — don't fly blind

Before real runs, run harmless probes and read the result. It removes guessing:

- Photoshop: report `app.version`, `app.documents.length`, and **enumerate
  action sets** to confirm the action you'll call is actually loaded.
- After Effects: open the template and **list the folder/bin tree** so your
  import paths are correct.

Enumerate PS action sets:

```javascript
function actionSets(){ var i=1,out=[];
  while(true){ var r=new ActionReference(); r.putIndex(charIDToTypeID("ASet"), i);
    var d, lvl=$.level; $.level=0; try{ d=executeActionGet(r);}catch(e){break;} finally{$.level=lvl;}
    if(d.hasKey(charIDToTypeID("Nm  "))) out.push(d.getString(charIDToTypeID("Nm  "))); i++; }
  return out; }
```

---

## 6. Operational notes

- **App names** must match the AppleScript app name exactly (`"Adobe Photoshop
  2026"`, `"Adobe After Effects 2026"`). Keep them in config.
- **Timeouts**: real jobs (opening many frames, running an action per layer) take
  minutes — give `subprocess` a generous timeout (e.g. 600s).
- **Warm the apps** (`open -a …`) before a demo so the first call isn't slow.
- **Keep a dry-run mode** that only logs the generated plan / writes the `.jsx`
  without executing — you'll test 90% of your logic without a farm of open apps.
- Surface stderr from `osascript`; Adobe error numbers (`-1728`, `-609`) are your
  breadcrumbs.

---

## 7. Checklist

- [ ] Generate JSX as text; inject values via `json.dumps`.
- [ ] Photoshop: `read … as «class utf8»` OUTSIDE `tell`, pass text to
      `do javascript`; return a value string from the JSX.
- [ ] After Effects: `open -a` + poll until scriptable (beat `-609`).
- [ ] After Effects: get results via a file the JSX writes (DoScriptFile returns
      only a status).
- [ ] After Effects: close-without-saving before opening a project.
- [ ] Select layer explicitly before `app.doAction`; `displayDialogs = NO`.
- [ ] Probe versions / action sets / bins before real runs.
- [ ] App names + action names in config; generous timeouts; dry-run mode.
