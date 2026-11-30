# QCo

QCo is a small, local editor for qualitative coding of interview transcripts.
You highlight passages in a transcript, attach codes from a hierarchical
codebook, and write memos. QCo then lets you compare codes across
participants, export quotes, and share the whole project with a collaborator
as a single file.

QCo runs on your own computer. It starts a small web server that only your
computer can reach, and you use it in your browser. Your data stays in an
ordinary folder of text and JSON files.

![QCo coding view](docs/screenshot.png)

## What it does

- **Code transcripts.** Select text in a turn to make an excerpt, add codes
  with a search-as-you-type code finder, and write a memo.
- **Manage the codebook.** Add, rename, merge, describe and delete codes. Every
  excerpt is updated automatically.
- **Look across participants.** A table shows each code against each
  participant. A list shows every excerpt of one code, from everyone or from
  one person. Both export to Markdown or CSV.
- **Share with collaborators.** Tick which sessions' coding and which
  transcripts to send, and QCo makes one `.qco` file with them and the
  codebook. If your collaborator already has the project, QCo shows what the
  file would change, and they choose per session to replace, merge or keep
  their own. Each excerpt and code records who added and who last edited it,
  and the names can be hidden with one click.
- **Stay safe.** Every change can be undone. Every overwritten file is kept in
  a history folder, and snapshots save the whole coding at a point in time.
  Each person also has a personal backup, outside the project, of everything
  they added. If any of it is lost or overwritten, QCo says so and puts it back
  with one click.

## Install and run

You need Python 3.9 or newer. Nothing else is required.

```
git clone <this repository>
cd QCo
python3 qco.py
```

Your browser opens QCo's home page. On Windows, use `python` instead of
`python3`.

The code finder ranks results better if scikit-learn is installed. This is
optional:

```
python3 -m pip install -r requirements.txt
```

## Opening a shared project

If someone sent you a `.qco` file, either drop it on QCo's home page, or run:

```
python3 qco.py path/to/their-project.qco
```

A project that is new to you is unpacked into QCo's `data` folder. If you
already have the project, the file's new sessions are added to your copy. QCo
only asks when your copy and the file disagree. A plain zip of a project folder
works too.

Projects you create are also kept in the `data` folder, which git ignores.
Click **QCo** in the top bar to get back to the home page.

## Documentation

[MANUAL.md](MANUAL.md) explains every feature, the project folder, the
transcript format, and how to work with collaborators.

## Tests

```
python3 -m unittest discover tests
```

## Project files at a glance

```
my-project/
  qco-project.json                project name and settings
  codebook.json                   the codes and a log of codebook changes
  transcripts/<participant>/<session>.txt
  coding/<participant>.json       excerpts, codes, memos and who made them
  .qco/                           generated files; safe to delete
```

**Keeping data out of git.** The `.gitignore` ignores everything at the top of
this folder except the tool's own files. A project folder you create inside the
QCo folder is therefore never committed, whatever you name it. Transcripts,
coding files, `.qco` files and zips are ignored everywhere except in the
made-up test project in `tests/sample-project`. If you add a new tool file at
the top level, add a `!/name` line for it in `.gitignore`. Before your first
push, run `git status` and check that no participant data is listed.

Transcripts use one line per turn:

```
Speaker 1 [00:01:07.01 - 00:01:11.29]: What the speaker said.
```
