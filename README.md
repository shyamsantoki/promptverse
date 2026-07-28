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
