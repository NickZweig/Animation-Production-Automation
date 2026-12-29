# Animation Production Automation

Two macOS desktop apps over one shared core (`animprod_core`) that take the
repetitive work out of a 2D animation post-production pipeline:

- **Lizards Automation** — *does* the work: Photoshop rotoscoping and After
  Effects compositing assembly, one shot at a time.
- **Production Manager** — *manages the files around it*: reads the Notion
  tracker, compares it against what is on disk, and proposes the folders to
  create, the files to move or rename, and the tracker statuses to update.

Both apps share two design rules that run through the whole project:

- **Notion is read-only truth for status, the filesystem is truth for work.**
  There is no separate shot database.
- **Propose, then apply.** Nothing is changed on its own — every run produces a
  plan you approve, and file changes can be undone.

```{toctree}
:maxdepth: 2
:caption: Getting started

installation
```

```{toctree}
:maxdepth: 2
:caption: User guides

user-guide/lizards-automation
user-guide/production-manager
```

```{toctree}
:maxdepth: 2
:caption: Integrations

integrations/notion
integrations/adobe
integrations/adobe-versions
integrations/packaging
```

```{toctree}
:maxdepth: 2
:caption: Reference

api/usage
api/index
```
