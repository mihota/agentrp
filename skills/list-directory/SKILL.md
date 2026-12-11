# List a directory

When the user asks to list a directory, run:

```sh
python skills/list-directory/list_directory.py [path]
```

Pass the requested directory as `path`. If the user did not specify one, omit
the argument to list the current working directory. Return the script's ASCII
table with file type, permissions, name, owner, and group. Do not silently
replace a failed listing with a partial or guessed result. Shell execution
continues to follow the approval rules in specification 0001.
