# setup puts agents.json in the wrong folder

I ran setup with the gemini provider and `--no-chat` and then could not find my config. It turned out to be in the folder I ran the command from:

```
Configuration saved at <cwd>\.openminion\agents.json (provider: Gemini)
```

There is nothing in my home folder. This is confusing, please fix.
