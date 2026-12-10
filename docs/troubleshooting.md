# Troubleshooting

By default faire prints only what a command did. To see how it got there, raise the log level.
Log messages go to standard error, so a command's result stays usable.

```bash
faire -v plan                  # info
faire -vv plan                 # debug: each fallback's cause, every git and git-annex command
FAIRE_LOG_LEVEL=debug faire plan
FAIRE_LOG_LEVEL=8 faire plan   # also process ids, and git-annex's own --debug
```

The flags and `FAIRE_LOG_LEVEL` set the level of both faire and DataLad; a flag wins over the
variable. The flags go before the command: `faire -vv plan`. The `faire` processes that a
command starts, such as the merge drivers, log at the same level.

Two more variables narrow or widen this:

- `DATALAD_LOG_LEVEL` decides for DataLad alone, for example `warning` to read faire's messages
  without every git command.
- `GIT_TRACE=1` adds git's own trace. It shows only at debug level, because DataLad captures
  what git prints.

```bash
DATALAD_LOG_LEVEL=warning faire -vv plan
GIT_TRACE=1 faire -vv plan
```

## In CI jobs

Set `FAIRE_LOG_LEVEL` as a CI/CD variable: on the project (**Settings > CI/CD > Variables**), or
for one run when starting a pipeline by hand. Remove it afterwards, as debug logs are long and
anyone who can read the job logs can read them. Tokens are hidden from the output, but paths,
URLs and file names are not.
