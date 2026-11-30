# QCo manual

QCo is an editor for qualitative coding. You open a transcript, select a
passage, and attach codes from a codebook. QCo keeps every project in an
ordinary folder of files on your computer, and it can package a project into
one file that you send to a collaborator.

This manual explains how to install QCo, how to code, and how to share a
project.

**Contents**

1. Installing and starting QCo
2. The home page
3. What is inside a project folder
4. Adding transcripts
5. The QCo window
6. Reading a transcript
7. Coding: creating and editing excerpts
8. The code finder
9. Changing the codebook
10. Every excerpt of one code
11. Comparing participants and exporting quotes
12. Names: who added and edited what
13. Sharing with a collaborator
14. Undo, history and snapshots
15. Project settings
16. Problems and messages
17. Keyboard shortcuts
18. Troubleshooting
19. Quick reference

---

## 1. Installing and starting QCo

QCo needs **Python 3.9 or newer**. To check, open a terminal and type
`python3 --version`. On Windows the command is `python --version`. If Python
is missing, install it from python.org.

1. Download or clone the QCo folder.
2. Open a terminal in that folder.
3. Type `python3 qco.py` and press Enter.

QCo prints a line such as `QCo 1.0.0 is running at http://localhost:8765/`
and opens that address in your browser. Keep the terminal window open while
you work. To stop QCo, press Ctrl+C in the terminal.

**Optional: a better code finder.** QCo works without any extra software. If
the Python package scikit-learn is installed, the code finder ranks codes by
meaning more reliably. To install it, run
`python3 -m pip install -r requirements.txt` once.

**Starting with a project or a shared file.** You can also name what to open:

- `python3 qco.py path/to/project` opens a project folder directly.
- `python3 qco.py path/to/file.qco` receives a shared file (a `.qco` file or a
  zip of a project). It works exactly like dropping the file on the start
  screen. See section 13.

**Is my data private?** QCo only accepts connections from your own computer.
Nothing is sent anywhere unless you share a file yourself.

## 2. The home page

QCo opens on its home page. You can always get back to it by clicking **QCo**
at the left of the top bar. This closes the open project. Your work is
already saved.

- **Your name.** The first time, QCo asks what to call you. Your name is
  recorded on every excerpt and code you add or edit, so collaborators can see
  who did what (section 12). It is stored on your computer, not in the
  project. To change it, click **Not you?** next to the greeting.
- **Your projects.** Each project is a card showing its name, how many
  participants, sessions and excerpts it has, and when it was last changed.
  The most recently used project comes first. Click a card to open it.
- **New project.** Click the **New project** card, type a name, and press
  Enter or click **Create**. QCo creates the project and opens its
  Transcripts tab, where you add transcripts.
- **Shared files.** Drop a `.qco` file from a collaborator anywhere on the home
  page, or click **browse** to choose it. A zip of a project folder also
  works. You are never asked where to put it. A new project appears among
  your projects. If you already have the project, the file's new sessions and
  codes are added to it. QCo only stops to ask when your copy and the file
  disagree (section 13).
- **Projects in other folders.** At the bottom, **Open a project from another
  folder** opens a project kept outside QCo. Such projects are marked
  **Elsewhere** on their card. The × on the card removes it from the list but
  does not delete anything.

**Where projects are kept.** New and received projects go into the `data`
folder inside the QCo folder. Git ignores this folder, so if you keep QCo in a
git repository, your participants' data is never committed. To keep projects
somewhere else, set the `QCO_DATA` environment variable before starting QCo,
for example `QCO_DATA=~/Research/qco-projects python3 qco.py`.

**If no folder dialog appears.** On some computers QCo cannot show the
system's folder dialog. At the bottom of the home page, open **Type a folder
path**, paste the full path of the folder, and click **Open** or **Create a
project here**.

## 3. What is inside a project folder

A project is one folder:

```
my-project/
  qco-project.json                the project name and settings
  codebook.json                   the codes, and a log of codebook changes
  transcripts/<participant>/<session>.txt
  coding/<participant>.json       the excerpts for that participant
  .qco/                           files QCo generates (see below)
```

- **Participants and sessions** are simply the folder and file names. For
  example, `transcripts/P3/Interview2.txt` is participant P3, session
  Interview2. Names may use letters, digits, `_`, `.` and `-`.
- **Coding files** hold one entry per excerpt: the line where the turn starts,
  the first and last words of the excerpt, its codes, its memo, and who added
  and edited it. They are plain JSON, so they can be read and compared with
  ordinary tools.
- **The `.qco` folder** holds files QCo builds from the others, plus your
  undo history and snapshots. You never need to edit it. It is not included
  when you share a project. If it is deleted, QCo rebuilds it the next time
  the project opens, though old history copies and snapshots are lost.

**The transcript format.** A transcript is a plain UTF-8 text file. Each turn
begins on a new line like this:

```
Speaker 0 [00:00:00.00 - 00:00:12.40]: Can you tell me how you got involved?
Speaker 1 [00:00:12.40 - 00:01:05.10]: Sure. I moved here three years ago.
```

- The speaker label must be `Speaker` and a number.
- The part in square brackets is shown as the time of the turn. It can be any
  text without square brackets.
- A line without a speaker label continues the turn above it, as a new
  paragraph.
- A line made only of dashes, such as `────`, marks a break in the recording
  and is ignored.

**Excerpts are tied to words, not positions.** QCo finds each excerpt by its
first and last words within its turn. Small changes elsewhere in a transcript
therefore do not break the coding. If you change the words inside an excerpt,
QCo can no longer find it, and it reports a problem (section 16).

## 4. Adding transcripts

There are two ways to add a transcript.

- **In QCo.** Open the **Transcripts** tab and click **Add transcript**.
  Choose the text file, then type the participant and session names. QCo
  checks the format and copies the file into the project. If the file does not
  follow the format in section 3, QCo says which line is the problem.
- **By copying files.** Put the file at
  `transcripts/<participant>/<session>.txt` inside the project folder, then
  click **Reload** in the Transcripts tab.

QCo never changes a transcript after it has been added.

## 5. The QCo window

The bar at the top has five tabs:

- **Coding** shows one transcript at a time. This is where you code.
- **Transcripts** lists every transcript, coded or not.
- **Across participants** shows every code against every participant.
- **Codebook** is where you rename, merge, describe, add and delete codes.
- **Code excerpts** lists every excerpt of one code.

You can switch tabs with ⌥1 to ⌥5 (Alt+1 to Alt+5 on Windows).

**QCo**, at the far left, takes you back to the home page.

On the right of the top bar are these buttons:

- **The project name** opens the Project window: settings, snapshots, sharing,
  and closing the project.
- **Share…** lets you choose what to send and downloads it as a `.qco` file (section 13).
- **Names: on / off** shows or hides who added and edited each excerpt and
  code (section 12).
- **You:** shows your name. Click it to change your name.
- **Undo** reverts the last saved change (section 14).
- **?** lists the keyboard shortcuts.

## 6. Reading a transcript

The Coding tab has a toolbar and three panes.

- **The toolbar** holds the file menu, where you pick a participant and
  session; the **Transcript** and **Excerpts** view buttons; the text-size
  buttons; and a search box. Transcripts that are not coded yet are listed
  under "Not coded yet".
- **The left pane** is the codebook. Each code shows how many excerpts in this
  transcript use it. Drag the border on its right to make it wider, and
  double-click the border to reset it.
- **The middle pane** shows the transcript. Coded passages are highlighted.
  Next to each other, excerpts alternate between three light colours so you
  can tell them apart. The open excerpt is shown in deep yellow. Turns by the
  participant have a plain background, and other speakers' turns are shaded.
- **The right pane** shows the open excerpt.

Ways to browse:

- **Transcript and Excerpts views.** Transcript shows every turn. Excerpts
  shows the coded passages as cards. Press T to switch.
- **Search.** Type in the search box. Only excerpts whose text, memo, codes or
  names match stay highlighted.
- **Filter by a code.** Click a code in the left pane. Only excerpts with that
  code, or any code beneath it, stay highlighted. Click **Clear filter** to
  remove the filter.
- **Step through excerpts.** Press J for the next excerpt and K for the
  previous one. With a search or filter on, J and K visit only the matches.
- **Text size.** Use **A−** and **A+**, or press `-` and `+`. Click the number
  between them to reset to 14 pixels. This changes only the middle pane, and
  QCo remembers it.

## 7. Coding: creating and editing excerpts

**To create an excerpt:**

1. Select text with the mouse inside one turn.
2. In the small bar that appears, click **New excerpt**, or press N.
3. The code finder opens (section 8). Add one or more codes.
4. Optionally write a memo in the right pane.
5. Click **Create excerpt**, or press ⌘S or ⌘Enter (Ctrl on Windows).

**To edit an excerpt,** click it. In the right pane you can:

- remove a code with ×;
- add codes with **＋ Find a code…** or by pressing `/`;
- edit the memo;
- click **Save**, or press ⌘S. Save works while you are still typing in the
  memo box. The memo is optional.

**To change what an excerpt covers,** open it, select the new text in the same
turn, and click **Set as span** in the selection bar, or press E. Then save.
An excerpt cannot move to a different turn; create a new one instead.

**To delete an excerpt,** open it and click **Delete excerpt**, or press ⌘⌫.

**Applying a code from the codebook pane.** Hover over a code in the left
pane. Click **✓** to add it to the open excerpt. Click **+** to add a new child
code beneath it: type the name, then press Enter to add it, or Shift+Enter to
add it and also apply it. Click **⋯** to open the code in the Codebook tab.

**Warnings.** After saving, QCo may warn you, while still saving the change:

- the excerpt overlaps another excerpt in the same turn;
- the excerpt has no codes;
- a non-participant turn got a code that the project does not allow there.
  This warning is only given if it is switched on in the project settings
  (section 15).

## 8. The code finder

The code finder is a search window for choosing codes. You do not need to
remember a code's exact name. Describe what the passage is about, and the
finder ranks the codes that fit.

- **Opening it.** Press `/` with an excerpt open, or click **＋ Find a code…**.
  It also opens on its own when you create an excerpt.
- **Before you type,** it suggests codes that were used on similar excerpts.
- **When you type,** it compares your words with each code's name, the names
  of its parent codes, its description, and the excerpts and memos it was
  already used on.
- **Each result** shows the code's path, why it matched, how often it is used,
  and an example excerpt.
- **Narrowing to a branch.** Click a part of a result's path to search only
  inside that branch. Click a level in "Searching inside" to step up, or press
  Backspace in the empty search box to go back.
- **Adding codes.** Click a result, or move to it with ↑ and ↓ and press
  Enter. The finder stays open, so you can add several codes. Press Esc to
  close it, then save.

The finder works best when scikit-learn is installed (section 1). Without it,
QCo uses simpler word matching and does not show example excerpts.

If your study has several sessions per participant that use different parts
of the codebook, you can make the finder suggest only codes used in the
session you are coding (section 15). With that setting on, a code counts as
belonging to the sessions where it, or the codes beneath it, have been used.
A code that has not been used anywhere yet is suggested everywhere.

To keep a whole branch out of some sessions before it has been used, add a
`sessions` list to that branch in `codebook.json`. For example,
`"sessions": ["W2"]` on a top-level code keeps it and every code beneath it
out of the suggestions in W1. The branch is still suggested anywhere it is
actually used. Codes beneath a branch can have their own `sessions` list.

## 9. Changing the codebook

Open the **Codebook** tab. The left side lists every code with the number of
excerpts that use it, counting the codes beneath it, across all participants.
Type in **Filter codes…** to find a code. Click a code to see its summary on
the right. Double-click a code to go straight to its excerpts.

The summary shows the code's path, its description, its counts, a **View
excerpts** button, and its history: its old names, codes merged into it, and
who added or changed it. Below the summary is a row of actions. Click one to
open its form.

- **Edit description.** The description helps the code finder and your
  collaborators.
- **Rename.** Every excerpt keeps the code under its new name. The old name is
  remembered.
- **Merge.** Choose a target code. Every excerpt with this code gets the target
  instead, and its child codes move under the target. Use this when two codes
  mean the same thing.
- **＋ Child code.** Add a code beneath this one. "First seen in" can record
  where the code first came up, such as "P3 Interview2".
- **Delete.** This works only for a code that no excerpt uses and that has no
  child codes.

To add a top-level category, click **New category** in the toolbar.

Every rename, merge, addition and deletion is recorded in the codebook's log,
with the date and your name.

## 10. Every excerpt of one code

The **Code excerpts** tab lists every excerpt that has one code. To open it,
click **View excerpts** in the Codebook tab, or double-click a code there.

- The list starts with all participants. The row of participant buttons, such
  as "P3 (14)", narrows it to one person.
- The session buttons choose the sessions.
- **Include codes beneath it** also lists excerpts of the code's child codes.
- **Participant turns only** hides other speakers' turns.
- The search box keeps only excerpts whose text, memo or codes match.
- Click a card to open that excerpt in the Coding tab. Click a code on a card
  to see that code's excerpts instead.
- **Export Markdown** and **Export CSV** save the list as shown.

## 11. Comparing participants and exporting quotes

The **Across participants** tab is a table. Each row is a code and each column
a participant. A number counts that participant's excerpts with the code, or a
code beneath it. Darker cells have more excerpts.

- The session buttons, **Participant turns only**, **Hide unused codes**, the
  row order and the filter box change what is shown.
- Click a code to see its excerpts from everyone. Click a number to see one
  participant's excerpts.
- **Export table** saves the table as a CSV file. The excerpt list can be
  exported as Markdown or CSV.

The **Transcripts** tab lists every transcript with its status, its number of
excerpts, the number of words the participant spoke, and its number of turns.
**All**, **Coded** and **Not coded yet** filter the list. Click a row to open
the transcript; **Start coding** opens a transcript that has no excerpts yet.

## 12. Names: who added and edited what

QCo records a name on everything you create or change:

- each excerpt records who added it and who last edited it, with the date;
- each code records who added it and who last renamed or changed it;
- the codebook log records who made each codebook change.

The names appear under the excerpt in the right pane, on excerpt cards, and in
the Codebook tab. The search box in the Coding tab also matches names, so
typing a name shows that person's excerpts.

**To hide the names,** click **Names: on** in the top bar. It changes to
**Names: off** and the names disappear everywhere. This is useful when you
want to look at the coding without being influenced by who did it. Click again
to show them. The setting is remembered on your computer. Hiding the names
does not remove them from the project.

The name used is the one shown on the **You:** button. If no name is set,
nothing is recorded.

## 13. Sharing with a collaborator

### Sending

Click **Share…** in the top bar, or **Share…** in the Project window. A list
shows every session of every participant, with two boxes:

- **Coding** sends your excerpts for that session.
- **Transcript** sends the transcript file.

Everything is ticked at first. Untick what you do not want to send. **All
coding** and **All transcripts** tick or untick a whole column. For example,
if your collaborator already has the transcripts, untick **All transcripts**
and send only coding.

The codebook and the project settings are always included, whatever you tick.
The codebook is needed to show the coding: every code your excerpts use must be
in it. It also carries the code descriptions and the log of codebook changes.

Click **Download .qco file**. QCo saves a file named like
`My-project-2026-11-29.qco`, or `My-project-2026-11-29-part.qco` if you left
something out. A `.qco` file is an ordinary zip file. Besides your files, it
holds a short list of what was sent and a fingerprint (checksum) of every
file, so the receiver can tell if anything was damaged on the way.

If you send transcripts, the file contains your participants' words. Send it
only through a channel that is appropriate for your data, under the rules of
your study.

### Receiving

Your collaborator receives the file in one of three ways:

- They drop it on QCo's home page, or click **browse** there to choose it.
  (Click **QCo** in the top bar to get to the home page.)
- With a project open, they click **Apply a received file…** in the Project window.
- They run `python3 qco.py the-file.qco`.

What happens next depends on whether they already have the project. Every
project has a hidden ID, and every copy made from a shared file keeps it, so
QCo can recognize copies of the same project.

- **They do not have it yet.** QCo unpacks the project into a new folder in
  its data folder, rebuilds everything, and opens it. No folder is asked for.
- **They already have it, and nothing conflicts.** For example, the file only
  holds sessions they do not have yet, plus sessions that are identical to
  theirs. QCo opens their copy and adds the new transcripts, coding and codes
  right away. A message says what was added. A snapshot is taken first.
- **They already have it, and something conflicts.** For example, a session
  is coded differently in the file and in their copy, or a code's description
  differs. QCo opens their copy and shows the review window described below.
  Nothing changes until they click **Apply**.

**Apply a received file…** in the Project window always shows the review
window, and always applies the file to the open project.

### Choosing what to apply

The review window lists each transcript and each session of coding in the
file.

- **Identical** items are listed together at the end. Nothing needs doing.
- **New** items are ones the receiver does not have yet. The choices are
  **Add** or **Skip**.
- **Different coding.** The window says how the two versions differ, for
  example "2 excerpts are only in theirs; 1 is only in yours; 3 differ (1 of
  these was edited more recently by you)". There are three choices:
  - **Replace with theirs** makes this session exactly like the sender's.
    Excerpts that only the receiver had are removed.
  - **Merge** keeps excerpts from both sides. If both people changed the same
    excerpt, the more recently edited version wins. If both edits were made
    in the same minute, the receiver's version is kept. An excerpt that the
    sender deleted stays in the receiver's copy, because QCo cannot tell a
    deletion apart from a new excerpt.
  - **Keep mine** leaves the receiver's coding of that session as it is.

  QCo suggests **Replace** when that would lose nothing of the receiver's. It
  suggests **Merge** when replacing would discard some of the receiver's
  excerpts or more recent edits. The receiver can change any suggestion.
- **Different transcript.** The choices are **Keep mine** (the suggestion) or
  **Replace**. Replacing a transcript can break excerpts that point into it,
  so QCo says how many of the receiver's excerpts are in that session.

QCo also warns when coding would land on a transcript that differs from the
sender's, or when the receiver does not have the transcript at all. Those
excerpts may not find their place, and they would be listed as problems.

**The codebook.** The sender's codes that the receiver does not have are
always added, so all of the sender's coding can be shown. Nothing in the
receiver's codebook is removed or renamed. If some codes have different
descriptions, the receiver chooses **Keep my descriptions** or **Use their
descriptions**. If one person renamed a code, the other's copy will show both
names afterwards. Use **Merge into…** in the Codebook tab to join them.

**Settings.** If the sender's project settings differ, the receiver chooses
**Keep my settings** (the suggestion) or **Use theirs**.

**Safety.** Before applying, QCo takes a snapshot named "Before applying the
file from …". To go back, restore it in the Project window (section 14). Every
file QCo overwrites is also kept in `.qco/history/`.

### A plain zip also works

You can also zip a project folder by hand, or zip only some of its files, and
send that. It must contain `qco-project.json`. The project may be inside a
folder within the zip. QCo ignores the `.qco` folder and files that are not
part of a project, such as `__MACOSX`. A hand-made zip has no fingerprints, so
QCo cannot check it for damage. If the project file has no ID, QCo cannot tell
whether it is the same project, and says so in the review window.

### Checks

QCo refuses a file that is not a zip, has no `qco-project.json`, or contains
paths that point outside the project. It reports any file that differs from
its fingerprint, and any excerpt that no longer matches its transcript.

### Working together well

The choices above work best when each session is coded by one person at a
time. For example, you might code P1 to P8 while your collaborator codes P9
to P16, and you send each other only your own sessions. If you both edit the
same session, **Merge** keeps both people's excerpts. Still, read the result,
because two people may have marked the same passage separately.

## 14. Undo, history and snapshots

**Undo.** The **Undo** button, or ⌘Z when you are not typing, reverts the last
saved change. Hover over the button to see which change it will undo. Click it
again to go back further. The undo list covers everything since the project
was opened, and is cleared when the project is closed or QCo stops.

**History.** Before QCo overwrites a project file, it copies the old version
into `.qco/history/` with the date and time in its name. To go back after QCo
has stopped, close the project, copy the version you want back into place
(for example, to `coding/P3.json`), and open the project again.

**Snapshots.** A snapshot saves the codebook and all coding at one moment.
Open the Project window, type an optional label such as "before merging
codes", and click **Take snapshot**. To go back, click **Restore** next to a
snapshot. QCo first takes a snapshot of the current state, so a restore can be
undone by restoring that one. Snapshots are kept in `.qco/snapshots/` and are
not shared.

**Starting one participant again.** Sometimes you want to recode one
participant, or one of their sessions, from scratch without losing the old
coding. In the Project window, under **Restore and clear apply to**, choose the
participant and, if you like, one session. Then click **Clear this coding…**.
QCo takes a snapshot named "Before clearing …" and removes those excerpts. The
codebook and every other participant stay as they are.

To bring the old coding back later, choose the same participant and session,
then click **Restore** next to the snapshot you want. Only that part is
replaced, so work you have done elsewhere since then is kept. QCo takes a
snapshot of the current state first, so you can switch back and forth. If the
old coding uses a code that you have since deleted or renamed, QCo restores
nothing and lists the missing codes. Add them back first, or restore the whole
snapshot. When **The whole project** is chosen, Restore replaces everything, as
described above.

**Your personal backup.** Undo, history and snapshots all live inside the
project folder. They cannot help if the project itself loses your work: for
example, if a shared file is applied with **Replace**, someone restores an old
snapshot, or the project folder is deleted. So QCo also keeps a personal
backup for each person.

- **What it keeps.** Every excerpt you save, every code you add or describe,
  and every transcript you add, in full, with the date. Your own deletions and
  undos are recorded too, so something you removed on purpose is not reported
  as lost.
- **Where it is.** In your QCo settings folder, outside the project:
  `~/.qco/backups/<project ID>/<your name>.jsonl`. QCo only ever adds to this
  file. Nothing in the project can change or delete it, and it is never part
  of a shared file or of git.
- **How you know something is lost.** QCo compares your backup with the
  project whenever something changes. If any of your work is missing, or was
  changed by someone else, a warning appears in the top bar, for example
  "⚠ 2 of your changes need attention".
- **Getting it back.** Click the warning, or **Review…** under **Your backup**
  in the Project window. Each item shows your version and what is in the
  project now. Tick items and click **Restore my version**. A restore can be
  undone. If a change was intended, for example your collaborator improved
  your memo, tick it and click **The change is fine, stop showing it**. Your
  backup still keeps your version.
- **Sending it to someone.** **Download my backup** saves the whole backup as
  one file, for example to send to the project lead if your computer is being
  replaced.

The backup belongs to the name you entered in QCo. If you change your name,
QCo starts a new backup under the new name, and the old one stays where it is.
Excerpts that were brought in from another tool, or that were made before
backups existed, are not in anyone's backup until someone edits them in QCo.

## 15. Project settings

Open the Project window by clicking the project name in the top bar.

- **Project name** is shown in the top bar and used for shared files.
- **Participant speakers** lists the speaker labels that count as the
  participant, for example `Speaker 1`. Their turns get a plain background and
  are counted as participant turns. Everyone else is named with **Name for
  everyone else**, for example "Researcher" or "Interviewer".
- **Code finder suggests only codes used in the same session.** Turn this on if
  different sessions use different parts of the codebook.
- **Warn when a non-participant turn gets a code not in this list.** Turn this
  on if your convention is to code interviewer turns only with a few codes.
  List those codes, one per line, by name or by the end of their path.

Settings are saved in `qco-project.json` and travel with shared files.

**Different speakers in one transcript.** If one transcript uses a different
speaker label for the participant, add it under `speaker_overrides` in
`qco-project.json`. For example, `"speaker_overrides": {"P15/Interview2":
["Speaker 2"]}`.

## 16. Problems and messages

After each save, a short message appears at the bottom of the screen. Green
means it was saved, orange means it was saved with a warning, and red means
nothing was saved. The red message says why.

**The problem bar.** If QCo cannot place an excerpt, an orange bar appears
under the top bar. Click it to see the list. Common causes are:

- **"start phrase not found" or "end phrase not found."** The words of the
  excerpt are no longer in the turn, usually because the transcript was edited.
  Undo the transcript change, or fix the start or end phrase in
  `coding/<participant>.json`, then click **Reload** in the Transcripts tab.
- **"no speaker turn starts on that line."** Lines were added or removed above
  the excerpt, so the turn moved. Update the `line` number in the coding file.
- **"unknown code."** The code is not in the codebook. Add it again, or remove
  it from the excerpt.

Excerpts with a problem are not shown until the problem is fixed. Nothing is
deleted.

## 17. Keyboard shortcuts

Press **?** in QCo to see this list. On Windows, use Ctrl in place of ⌘ and Alt
in place of ⌥.

Anywhere:

- ⌘S or ⌘Enter saves the open excerpt, even while you type in the memo box.
- ⌘Z undoes the last change when you are not typing in a box.
- ⌥1 to ⌥5 switch tabs.
- ? shows the list of shortcuts.

In the Coding tab:

- / opens the code finder.
- N makes a new excerpt from the selected text.
- E sets the selected text as the open excerpt's span.
- J and K open the next and previous excerpt.
- T switches between Transcript and Excerpts.
- \+ and - make the transcript text larger and smaller.
- ⌘⌫ deletes the open excerpt, after asking.
- Esc clears the selection, or closes the open excerpt.

In the code finder, ↑ and ↓ move, Enter adds, Backspace in the empty box goes
back one level, and Esc closes it.

## 18. Troubleshooting

- **The browser does not open.** Copy the address printed in the terminal,
  such as `http://localhost:8765/`, into your browser.
- **"This page must be opened as http://localhost:…"** QCo only answers pages
  opened as `localhost` or `127.0.0.1`. Use the address printed in the
  terminal. This rule, and a check that every change comes from QCo's own
  page, stop other websites open in your browser from reading or changing
  your projects.
- **"Address already in use" or another program uses the port.** Start QCo
  with another port: `python3 qco.py --port 8800`.
- **The page looks broken after an update.** Reload the page with Shift held
  down.
- **The page says the coding changed on disk.** The files were changed outside
  QCo, or in another QCo window. Reload the page and redo the last edit.
- **"The selected text also appears earlier in this turn."** QCo finds
  excerpts by their words. Select a slightly longer or different stretch.
- **A transcript shows "Cannot read" in the Transcripts tab.** Hover over the
  label to see which line breaks the format in section 3.
- **No folder dialog appears.** Use "Type a folder path instead" on the start
  screen.

## 19. Quick reference

| To do this | Do this |
| :---- | :---- |
| Start QCo | Run `python3 qco.py` in the QCo folder. |
| Create a project | On the home page, click **New project**, type a name and press Enter. |
| Go back to the home page | Click **QCo** at the left of the top bar. |
| Receive a shared file | Drop it anywhere on the home page. |
| Add a transcript | In the Transcripts tab, click **Add transcript**. |
| Make an excerpt | Select text in one turn, then press N. |
| Add a code | Press `/`, type a topic, then press Enter. |
| Save | Press ⌘S. |
| See every excerpt of a code | In the Codebook tab, double-click the code. |
| Hide or show names | Click **Names: on/off** in the top bar. |
| Share the project | Click **Share…**, tick what to send, and send the downloaded file. |
| Open a shared project | Drop the `.qco` file on the home page. |
| Apply a file to your copy | In the Project window, click **Apply a received file…**, choose per session, then **Apply**. |
| Save a restore point | In the Project window, click **Take snapshot**. |
| Recode one participant from scratch | In the Project window, choose them and click **Clear this coding…**. |
| Undo | Click **Undo** or press ⌘Z. |
