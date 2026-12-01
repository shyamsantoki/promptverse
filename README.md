# promptverse

Version control for LLM prompts, kept as plain files in your git repository.

Each prompt is a folder of full-text versions. One version is marked as active, and
named tags such as `prod` can point at others. All state lives in committed files, so
there is no database, no server and no lock file. `git clone` plus `pip install` is a
complete setup.

The command is called `prompt`. It works like database migrations, except that people
write the versions by hand.

promptverse manages the files. Loading a prompt into your application at run time is
not part of this release.

## Install

promptverse needs Python 3.12 or newer. It depends on `click` and `pyyaml`.

```console
pip install promptverse-py
```

For a command line tool, an isolated install keeps it out of your projects:

```console
uv tool install promptverse-py
pipx install promptverse-py
```

The package installs one command, `prompt`. Check it with `prompt --version`. The name on PyPI
is `promptverse-py`, and the Python package inside it is `promptverse`.

## Concepts

**Prompt.** A folder under the prompts directory. Its folder name is its identity. A name is
1 to 64 characters of lower case letters, digits, `_` and `-`, and starts with a letter or
digit. Names with dots, slashes or capitals are rejected before any path is built.

**Version.** One file holding the full text of the prompt at one point in its history. A
version never stores a diff, so every file can be read and reviewed on its own.

**Version ID.** A UTC timestamp, `YYYYMMDDTHHMMSSZ`. IDs sort by time as plain strings and
contain no characters that file systems dislike. The ID is also the file name.

**Parent and tree.** Every version except the first names one parent. The first version of a
prompt is the root and has no parent. The history is therefore a tree, not a line.

**Head.** A version with no children, the tip of a branch.

**Draft and sealed.** A new version is a draft that you can edit freely. Activating or sealing
it records a `sha256` of its body and config and the time. After that the file is sealed, and
`validate` reports any change to it.

**Active version.** The sealed version that the prompt currently serves. It is the single ID in
the `VERSION` file, and it is empty until the first activation. Only `upgrade` and `downgrade`
move it on purpose.

**Tag.** A name for a version, such as `prod`. A tag matches a lower case letter followed by up
to 31 letters, digits, `_` or `-`, and cannot be `head`, `base`, `current`, `latest` or `root`.
Tags are accepted wherever a version is expected.

**Placeholder.** A variable in the prompt text written `${name}`, where the name is letters,
digits and underscores and does not start with a digit. A doubled dollar sign is a literal one,
so `$${name}` is plain text, and a bare `$name` is plain text too.

**Type.** The kind of change a version makes, such as `fix` or `feature`. The root has the
type `initial`. The other types come from the configuration.

## Files on disk

```text
prompts.toml                 project configuration, found by walking up from the current folder
<prompts dir>/
  <name>/
    PROMPT.md                description, inputs, outputs and the changelog
    VERSION                  the ID of the active version, empty when none is active
    TAGS                     one "<tag> <version-id>" line per tag, sorted by tag (optional)
    <version-id>.md          one file per version
```

Text files are UTF-8 with `\n` line endings. A file written with `\r\n` or a byte order mark is
read correctly and is not rewritten unless a command changes it.

### Version file

YAML front matter between two `---` lines, one blank line, then the prompt text.

| Key | Required | Meaning |
| --- | --- | --- |
| `type` | yes | `initial` for the root, otherwise one of the configured types. |
| `message` | yes | One line of 1 to 200 characters saying what the version changes. |
| `parent` | yes | The parent's ID, or `ROOT` for the root. |
| `config` | no | A mapping of settings that travel with the prompt, such as a model name. Values must be JSON compatible. It is copied into every new draft. |
| `sha256` | when sealed | Hash of the body and the config. |
| `sealed_at` | when sealed | When the version was sealed, as an ID-format timestamp. |

The hash covers only the body and the config. Changing `parent` or `type`, which delete does when
it reparents or promotes a version, therefore does not break a seal. A sealed version needs both
`sha256` and `sealed_at`, and one without the other is an error. Unknown keys are kept and
reported as a warning.

### PROMPT.md

YAML front matter, then a changelog between two marker lines.

| Key | Meaning |
| --- | --- |
| `name` | Display name. It may differ from the folder name and is not changed by `rename`. |
| `purpose` | What the prompt is for (optional). |
| `inputs` | The placeholders the text expects, each with a `name` and an optional `description`. |
| `outputs` | A list of what the prompt produces (optional). |

The changelog sits between `<!-- changelog:start -->` and `<!-- changelog:end -->`, with one line
per version in ID order: `<parent or ROOT> -> <id> (<time>) [<type>]: <message>`. The tool
regenerates only that region and never adds markers to a file that lacks them.

### VERSION and TAGS

`VERSION` holds one ID and a newline, or nothing. `TAGS` holds one `<tag> <version-id>` line per
tag, sorted by tag. The file is removed when the last tag is removed.

## Using the command line

### Shared options

Options go after the subcommand name, as in `prompt delete --yes`.

| Option | Commands | Meaning |
| --- | --- | --- |
| `--name NAME` | all but `init`, `list` | The prompt to act on. `validate` checks every prompt without it. |
| `--config FILE` | all | Use this config file instead of searching for one. |
| `--no-input` | all | Never ask a question. A missing value is an error. |
| `--no-color` | all | Do not color output. The `NO_COLOR` variable does the same. |
| `--dry-run` | commands that write | Print what would change, as a plan, and write nothing. A summary line is marked `(dry run)`. |
| `-q`, `--quiet` | commands that write | Do not print informational lines. |
| `-y`, `--yes` | `update`, `delete`, `destroy` | Skip the confirmation. |
| `--json` | `list`, `current`, `heads`, `log`, `validate` | Print JSON and nothing else on stdout. |
| `--local` | `list`, `log` | Show times in the local time zone. The default is UTC. |

`prompt --version` prints the version of the tool. It is unrelated to the per-command
`--version TARGET` option, which names a prompt version.

### Choosing the prompt

With `--name`, that prompt is used, and a missing one is `E_PROMPT_NOT_FOUND` with the names
that exist. Without it, a terminal and exactly one prompt means that prompt is used, and a note
`Using prompt 'x'` goes to stderr. Anything else is `E_NAME_REQUIRED`, listing the prompts.
`destroy` never guesses: it always needs `--name`.

### Version targets

Wherever a command takes a version, it resolves the text in this order and stops at the first
match:

1. A relative token, only where the command allows it. `upgrade` takes `head` and `+N`.
   `downgrade` takes `base` and `-N`. N is a positive integer.
2. An exact version ID. A trailing `.md` is dropped, so a pasted file name works.
3. A tag.
4. A unique prefix of one version ID. A prefix that matches several is `E_AMBIGUOUS_TARGET`
   with the candidates listed. Prefixes usually need 9 or more characters.
5. Otherwise `E_VERSION_NOT_FOUND`.

On `upgrade` and `downgrade`, an argument that starts with a dash and is not `-N` is reported
as an unknown option.

### Questions and confirmations

A run is interactive when stdin is a terminal and neither `--no-input` nor
`PROMPTVERSE_NO_INPUT=1` is set. Then missing values are asked for, and commands that remove
things show their plan and ask `Proceed? [y/N]`. Otherwise nothing is asked: a missing value is
`E_MISSING_OPTION` and a needed confirmation is `E_CONFIRMATION_REQUIRED`, unless `--yes` is
given. Declining or interrupting a question aborts with exit status 1.

### Output and exit status

Results go to stdout. Errors and warnings go to stderr as `error[E_CODE]: message`, with
indented `hint:` lines, or `warning: ...`. With `--json`, stdout holds only JSON. `validate`
prints its findings on stdout.

| Status | Meaning |
| --- | --- |
| 0 | Success, including a command that had nothing to do and a `validate` with only warnings. |
| 1 | A domain error: a refused operation, an invalid state, `validate` errors, or `current` with no active version. |
| 2 | Bad usage: an unknown command or option, or a missing argument. |

Only `diff` uses color, and only when stdout is a terminal.

## Commands

| Command | What it does |
| --- | --- |
| [`init`](#prompt-init) | Create `prompts.toml` and the prompts directory. |
| [`add`](#prompt-add) | Create a prompt with a draft first version. |
| [`update`](#prompt-update) | Create a draft version derived from another one. |
| [`delete`](#prompt-delete) | Delete a version, or a version and everything below it. |
| [`destroy`](#prompt-destroy) | Remove a whole prompt. |
| [`upgrade`](#prompt-upgrade-and-prompt-downgrade) | Activate a newer version. |
| [`downgrade`](#prompt-upgrade-and-prompt-downgrade) | Activate an older version. |
| [`seal`](#prompt-seal) | Lock a version without activating it. |
| [`list`](#prompt-list) | List the prompts with their counts. |
| [`current`](#prompt-current) | Print the active version ID. |
| [`heads`](#prompt-heads) | List the tip of every branch. |
| [`log`](#prompt-log) | Draw the version graph. |
| [`diff`](#prompt-diff) | Compare two versions. |
| [`tag`](#prompt-tag) | Name versions: `set`, `rm` and `list`. |
| [`rename`](#prompt-rename) | Rename a prompt's folder. |
| [`sync`](#prompt-sync) | Regenerate the changelog in `PROMPT.md`. |
| [`validate`](#prompt-validate) | Check the configuration and every prompt. |

### prompt init

`prompt init [--dir PATH] [--force]`

Creates `prompts.toml` in the current folder and the prompts directory it names, and prints the
two `.gitignore` lines to add for the tool's temporary files. The command never edits
`.gitignore`. An existing prompts directory and the files in it are left alone.

- `--dir PATH` is the prompts directory, relative to the current folder. It defaults to
  `prompts`, and an interactive run asks for it. It must be a folder inside the project: an
  absolute path, a path that climbs out with `..` and the project folder itself are refused.
  `./prompts/` and `a/../b` are stored as `prompts` and `b`.
- `--force` overwrites an existing `prompts.toml`. Without it an existing file is
  `E_CONFIG_EXISTS`.
- If a parent folder already has a config, the command still creates a new project and says so
  on stderr.

### prompt add

`prompt add [--name NAME] [--title TEXT] [--description TEXT] [--input NAME[:DESC]]...
[--output TEXT]... [-m MESSAGE] [--from-file FILE | --text TEXT] [--activate]`

Creates a prompt: its folder, a `PROMPT.md`, an empty `VERSION` and a draft root version of type
`initial`. An interactive run asks for whatever was not given: the name, the title (default: the
name with `_` and `-` replaced by spaces), the description, each input, each output and the
message. A script has to give `--name`; the title defaults to the name and the rest are empty.

- `--input NAME[:DESC]` declares a placeholder. `--input` and `--output` can be repeated.
- `-m` is the message of the root version, one line of 1 to 200 characters. The default is
  `Initial version`.
- `--text` or `--from-file` gives the prompt text, and giving both is a usage error.
  `--from-file -` reads standard input, and either source must be valid UTF-8. A missing final
  newline is added. With neither, the root holds a template line that has to be replaced.
- `--activate` seals the root and makes it active in the same step. It runs the checks of
  `upgrade`, so the template text and an empty body are refused. Placeholders in the text that are
  not declared as inputs are a warning.
- A prompt that already exists is `E_PROMPT_EXISTS`.

### prompt update

`prompt update [--name NAME] -m MESSAGE [--type TYPE] [--version PARENT] [-y]`

Creates a draft version that starts as a copy of another version, body and config. The parent is
the active version, or `--version PARENT`, which can be any version of the prompt, a draft or one
on another branch. The active version does not change. Without an active version, `--version` is
required.

- `-m MESSAGE` is required, one line of 1 to 200 characters. An interactive run asks for it.
- `--type TYPE` must be one of the configured types and cannot be `initial`. The default is
  `default_type` from the configuration.
- If the prompt already has drafts, the command lists them and asks for confirmation, because a
  new draft starts another line of work. A script needs `-y`.
- The changelog in `PROMPT.md` gets a line for the new version.

### prompt delete

`prompt delete [--name NAME] --version TARGET [--cascade] [-y]`

Deletes one version file and repairs everything that pointed at it, in one atomic step. The plan
is shown first and confirmed unless `-y` is given. Git is the only way back.

- The children of the deleted version are given its parent, and their seals stay valid.
- If the active version is deleted, `VERSION` moves to the nearest sealed ancestor that survives,
  or becomes empty when there is none.
- Tags that pointed at deleted versions are removed.
- The changelog is regenerated.
- `--cascade` deletes the version and everything derived from it, and reparents nothing.
- A root with exactly one child can be deleted. The child becomes the new root and gets the type
  `initial`. A root with several children is `E_ROOT_HAS_BRANCHES`, a root with `--cascade` is
  `E_ROOT_CASCADE`, and the only version of a prompt is `E_LAST_VERSION`. The last two point
  to `destroy`.

### prompt destroy

`prompt destroy --name NAME [-y]`

Removes the whole prompt folder, with its versions, tags and `PROMPT.md`. `--name` is always
required, even when only one prompt exists. The plan lists every file in the folder and marks the
ones the tool does not manage. An interactive run asks you to type the exact prompt name, and a
script needs `-y`. Other prompts are untouched, and a damaged prompt can be destroyed.

### prompt upgrade and prompt downgrade

`prompt upgrade [TARGET] [--name NAME] [--force]`
`prompt downgrade [TARGET] [--name NAME] [--force]`

These two move the `VERSION` pointer and are the only commands that choose what is live.
`upgrade` goes to a newer version, meaning a descendant of the active one. `downgrade` goes to
an older one, meaning an ancestor. A target on another branch is `E_NOT_RELATED`, and a
target in the wrong direction is `E_WRONG_DIRECTION`. To switch branches, downgrade to the common
parent and upgrade from there.

| Command | Default | Relative targets |
| --- | --- | --- |
| `upgrade` | `head` | `head` is the single branch tip reachable from the active version. `+N` follows N child links. |
| `downgrade` | `-1` | `-N` follows N parent links. `base` is the root. |

A relative target that cannot be followed is an error: `E_AT_ROOT` past the root, `E_NO_CHILD` at
a tip, and `E_MULTIPLE_HEADS` or `E_MULTIPLE_CHILDREN` when there is more than one way to go.
Their hints list the candidates, and an explicit ID or tag always works. Moving to the version
that is already active changes nothing.

Activating a draft seals it first, and the seal and the new `VERSION` are written together.
Ancestors of the target are not sealed. Before a draft is activated the command refuses:

- text that is still the template, with `E_UNEDITED_TEMPLATE`, which `--force` does not override;
- an empty body, with `E_EMPTY_BODY`;
- a body and config identical to the parent's, with `E_UNEDITED_COPY`, which `--force` allows.

A sealed target whose text no longer matches its hash is refused with `E_SEAL_MISMATCH`.
Placeholders in the text that are not declared as inputs are a warning.

### prompt seal

`prompt seal --version TARGET [--name NAME] [--force]`

Seals a version without touching `VERSION`, so CI or an author can lock a version without making
it live. The target is a plain target, and an interactive run asks for it. Sealing a sealed
version says so and changes nothing. `--force` seals an unedited copy of its parent, and it
re-seals a version whose text was edited after sealing, which is the repair for
`E_SEAL_MISMATCH`. Repairing the active version prints a warning, because the live text changed.

### prompt list

`prompt list [--json] [--local]`

One row per prompt, sorted by name: the active version, the number of versions, drafts and heads,
and the time of the latest version. A prompt with no versions shows `0` and a dash. `--json`
prints an array of objects.

### prompt current

`prompt current [--name NAME] [--json]`

Prints the active version ID and nothing else, so it can be used in scripts. With no active
version it prints `no active version` on stderr and exits 1. `--json` prints the prompt name and
the version.

### prompt heads

`prompt heads [--name NAME] [--json]`

Lists the tip of every branch, ordered by ID: the ID, the type and message, whether it is a draft
or sealed, and `(active)` where it applies. `--json` prints an array of `id`, `type`, `message`,
`sealed`, `sealed_at` and `active`.

### prompt log

`prompt log [--name NAME] [--long] [--tree] [--ascii] [--json] [--local]`

Draws the versions as a graph in the style of `git log --graph`: newest first, every version
above its parent, with one column for each branch that is still open. A fork opens a second
column and a join line closes it, so a long chain stays in one column. The first line is the
prompt name and its active ID, then a blank line, then one row per version:

```text
<graph>  <id> (<markers>) [<type>] <message>
```

The markers are `active`, `head` and `tag: <name>` for each tag, in that order, and the
brackets are left out when none apply.

- `--long` adds `sealed <time>` or `draft`, the creation time taken from the ID, and the file
  path to each version row. `--local` shows those times in the local zone.
- `--tree` draws the tree from the root instead, with children in ID order, the status column and
  the markers at the end of the row. `--ascii` replaces its box characters with `+--` and `<-`,
  and it is chosen by itself when stdout cannot show UTF-8. The graph is plain ASCII already.
- `--json` prints the same document for both views: the name, the active ID and every version
  with its parent, children, type, message, seal, tags, `is_head` and `is_active`.

### prompt diff

`prompt diff [--name NAME] [--from A] [--to B] [--exit-code]`

Shows how the body and the config of two versions differ, as a unified diff with a header that
names both versions. `--to` defaults to the active version and `--from` to the parent of `--to`.
Any two versions can be compared, whatever branch they are on. Equal versions print
`No differences.` With `--exit-code` the status is 1 when they differ and 0 when they do not.
Without an active version and without `--to`, or with the root as `--to` and no `--from`, the
command asks for more information. Color is used only on a terminal.

### prompt tag

`prompt tag set TAG [--version TARGET] [--name NAME]`
`prompt tag rm TAG [--name NAME]`
`prompt tag list [--name NAME] [--json]`

Tags are stored in the `TAGS` file of the prompt.

- `set` points TAG at a version, creating the tag or moving it. `--version` defaults to the
  active version, and it takes any plain target, including another tag. Setting a tag where it
  already points changes nothing.
- `rm` removes a tag and says where it pointed. An unknown tag is `E_TAG_NOT_FOUND`, and the
  hint lists the tags that exist.
- `list` prints each tag, sorted, with the version it points at. `--json` prints an array.
- A bad or reserved tag name is `E_TAGS_FORMAT`. Tagging a draft is allowed, and `validate` warns
  about it.

### prompt rename

`prompt rename --name OLD --to NEW`

Renames the prompt's folder and nothing else. No file inside mentions the folder name, so
versions, tags and `VERSION` stay as they are, and so does the display name in `PROMPT.md`. A
warning reminds you to update the code and config that refer to the old name. A name that is
taken is `E_PROMPT_EXISTS`.

### prompt sync

`prompt sync [--name NAME]`

Regenerates the changelog region of `PROMPT.md` from the version files. Use it after a git merge
or after editing a version header by hand. Only the region between the markers changes, and
text around it is kept. With nothing to change it prints `changelog up to date`. Without markers
nothing is written and a warning says so. A missing `PROMPT.md` or broken front matter is an
error.

### prompt validate

`prompt validate [--name NAME] [--strict] [--json]`

Checks the configuration and every prompt, or one with `--name`, without changing anything. Every
finding is one line on stdout, `error[CODE] <path>: message` or `warning[CODE] <path>: message`,
or `No problems found.` The status is 1 if there is any error, and with `--strict` also if there
is any warning. `--json` prints `{"ok": bool, "problems": [...]}`, where each problem has
`prompt`, `code`, `severity`, `path` and `message`.

A file is checked until its first fault, so a version with two problems shows one at a time.
These errors make the status 1:

| Code | Meaning |
| --- | --- |
| `E_FRONTMATTER`, `E_FIELD` | A file has broken front matter, or a missing or wrongly typed field. |
| `E_BAD_VERSION_ID` | A file is named like a version but not a real UTC date and time. |
| `E_ROOT_COUNT`, `E_PARENT_MISSING`, `E_CYCLE` | The tree does not have exactly one root, a parent does not exist, or parents form a loop. |
| `E_ACTIVE_MISSING`, `E_ACTIVE_UNSEALED` | `VERSION` names a missing version or a draft. |
| `E_SEAL_PARTIAL`, `E_SEAL_MISMATCH` | Only one of the two seal fields is present, or a sealed version's text no longer matches its hash. |
| `E_CONFIG_VALUE` | A `config:` value is not JSON compatible, such as a YAML date. |
| `E_TAGS_FORMAT`, `E_TAG_MISSING` | `TAGS` is malformed, or a tag points at a version that does not exist. |
| `E_PROMPT_MD_MISSING` | A prompt has no `PROMPT.md`. |

These are warnings, which only fail the run with `--strict`:

| Code | Meaning |
| --- | --- |
| `W_NO_ACTIVE` | Nothing is active yet. |
| `W_UNEDITED_COPY` | A draft is identical to its parent. |
| `W_ID_ORDER` | A version's ID is not later than its parent's, usually a wrong clock. |
| `W_UNDECLARED_INPUT`, `W_UNUSED_INPUT` | The active text uses a placeholder that is not declared, or a declared input is not used. |
| `W_CHANGELOG_MARKERS`, `W_CHANGELOG_STALE` | The changelog markers are missing, or the region differs from what `sync` would write. |
| `W_TAG_DRAFT` | A tag points at a draft. |
| `W_UNKNOWN_KEY` | A key the tool does not know in a config or front matter. |
| `W_STRAY_FILE`, `W_STALE_TEMP` | A file in a prompt folder the tool does not use, or a temporary file left by an interrupted write. |

## Configuration

The project is configured by a `prompts.toml` file, which `prompt init` writes. The same keys
can instead sit under a `[tool.promptverse]` table in `pyproject.toml`.

| Key | Required | Meaning |
| --- | --- | --- |
| `format_version` | yes | The file format version. This release reads and writes `1`. A larger number stops every command with `E_FORMAT_TOO_NEW` and asks you to upgrade promptverse-py. |
| `dir` | yes | The prompts directory, relative to the folder that holds the config file. It must stay inside that folder. A folder that does not exist yet is fine, and one that is a file is an error. |
| `types` | no | The values `--type` accepts. Each is a lower case letter followed by up to 23 letters, digits, `_` or `-`, and `initial` is reserved for roots. The default is `fix`, `feature`, `refactor` and `chore`. |
| `default_type` | no | The type `update` uses when `--type` is left out. It must be one of `types`. The default is `fix`. |

Unknown keys are kept and reported by `validate` as a warning.

**Finding the config.** The first match wins:

1. the file given with `--config`;
2. the file named by the `PROMPTVERSE_CONFIG` environment variable;
3. a search from the current folder up to the root of the file system, where each folder is
   checked for `prompts.toml` first, then for a `pyproject.toml` that has a `[tool.promptverse]`
   table.

A relative path from 1 or 2 is taken from the current folder. Because `dir` is relative to the
config file, every command works the same from any subfolder of the project. If nothing is found
the error is `E_NO_CONFIG` with a hint to run `prompt init`.

### Environment variables

| Variable | Effect |
| --- | --- |
| `PROMPTVERSE_CONFIG` | The config file to use, as with `--config`. The option wins over the variable. |
| `PROMPTVERSE_NO_INPUT` | Set to `1` to never ask a question, as with `--no-input`. |
| `NO_COLOR` | Set to anything to turn color off. |
| `PROMPTVERSE_FAKE_NOW` | A fixed time in version ID format. It exists for tests. |

## Working with git

Commit `prompts.toml` and the prompts directory like any other source. Add the two lines that
`prompt init` prints to `.gitignore`, so the temporary files of an interrupted write are never
committed:

```text
.promptverse-tmp-*
.promptverse-bak-*
```

A fresh clone is a complete setup. Nothing has to be initialized, because every command reads
only these files.

A new version is a new file with a unique name, so two branches that each add a version do not
conflict on it. A merge can conflict in two files that both branches changed: the changelog
region of `PROMPT.md` and `VERSION`. To resolve it, take the changelog from either side and run
`prompt sync`, which rebuilds it from the version files. Then keep one version ID in `VERSION`
and remove the conflict markers. `prompt validate` reports a `VERSION` that still holds markers.

Deleting a version cannot be undone by the tool. Git is the way back.

## Safety

- **Atomic writes.** A command that changes several files, such as an upgrade that seals a draft
  and moves `VERSION`, writes them as one operation. New content goes to temporary files, the
  originals are moved aside, and everything is moved into place. If any step fails, the steps
  are undone and the command reports `E_WRITE_FAILED`. A process killed in between can leave
  `.promptverse-tmp-*` or `.promptverse-bak-*` files. `validate` warns about them and nothing
  deletes them for you.
- **Refusals change nothing.** A command that is refused leaves the files as they were, and a
  dry run prints its plan and writes nothing.
- **Seals.** The `sha256` covers the body and the config, so an edit to a version that is live is
  found by `validate` and refused by `upgrade`, `downgrade` and `seal` until you repair it
  deliberately with `seal --force`.
- **Paths.** Prompt names, tag names and version targets are checked against their patterns
  before any path is built, so `../x` and `a/b` never reach the file system. A prompt folder that
  is a link leading outside the prompts directory is refused with `E_PATH_ESCAPE`.
- **Read-only commands.** `list`, `current`, `heads`, `log`, `diff` and `validate` never write.
  A file that cannot be read is reported as a warning and the rest is still shown.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and needs Python 3.12 or newer.

```console
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

The tests need 80% coverage, which `pytest` enforces. `mypy` runs in strict mode. A
`pre-commit` configuration runs the formatter and the checks before each commit.

The package is in `src/promptverse`. The modules that decide things, such as `graph`, `graphlog`,
`resolve`, `frontmatter`, `hashing`, `changelog` and `validate`, take data in and return data
out. Files are read and written in a few places only (`store`, `apply` and `config`), and the
commands in `cli` are thin layers over them.

## License

promptverse is released under the MIT license. See the `LICENSE` file.
