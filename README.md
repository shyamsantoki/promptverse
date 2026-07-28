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
pip install promptverse
```

The package installs one command, `prompt`. Check it with `prompt --version`.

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
