# What leaves your computer

This document is generated from SnowFall's actual provider registry and configuration. If the configuration changes, this document changes with it.

## Your current setup: local-only

Every provider in this configuration runs on this machine (or none is configured at all). **Nothing is sent off this machine.**

## Who receives what

- **planner**: not configured - receives nothing.
- **decider**: not configured - receives nothing.
- **realtime**: not configured - receives nothing.
- **transcriber**: not configured - receives nothing.

## What never leaves, and what is never kept

- **Frames are never saved by default.** Screen images exist only while they are being used; they are not written to disk.
- **Logs hold action text and timings, not images.** You can read everything SnowFall did - as words and timings, not as pictures of your screen.
- **Keys sit in the OS keyring; held by the brain only, never written to logs or sent to the client.** They are stored in the OS keyring (service "snowfall").
- **Raw microphone audio is not streamed to a live provider** unless you turn that setting on; in this configuration it is off. Providers receive transcripts, not your voice.

