# Prompt: add a connector

Paste the text below into your coding agent (Claude Code or similar), opened in your clone
of this repository. Fill in the two blanks first.

- `<TOOL NAME>`: the tool to connect, for example Pipedrive, Typeform or Microsoft Teams.
- `<TYPE>`: `crm` (holds your contacts and owners), `source` (a form tool that receives
  leads) or `notifier` (sends messages to people).

```text
Build a Dexraflow connector for <TOOL NAME>. Its type is <TYPE>.

Read AGENTS.md and CONNECTORS.md first and follow AGENTS.md exactly. In short:

1. Pick a short lower-case name and run: dexraflow connector new <name> --type <TYPE>
2. Open <TOOL NAME>'s current official API documentation and read it before writing any
   call. Do not rely on memory. Tell me which pages you used.
3. Before any code, write what <TOOL NAME> promises to do in plain words in
   docs/connectors/<name>.md, from its current documentation, with links and the date.
   Reuse a promise type from dexraflow/promises.py where one fits. If none fits, stop and
   ask me. Never invent a promise from memory.
4. Implement the read methods and fill in the fixtures with made-up data and example.com
   addresses, including a case where the promise is kept and one where it is broken,
   until `dexraflow connector check <name>` passes.
5. Implement writes last, off by default, behind the write guard.
6. Use the narrowest permissions <TOOL NAME> offers and list them in the docs page.
7. Read credentials from environment variables only. Never print them. Do not ask me to
   paste a key into this chat: tell me which variable to set in .env.
8. Do not test writes on my production account. Tell me how to create a sandbox or
   developer account with <TOOL NAME>, and wait until I have one.
9. Show me the output of `dexraflow connector check <name>` and of `pytest` before you say
   it is done.
10. Leave the connector marked experimental until I confirm it, and its promise, on a
    sandbox account. List what you could not verify without a real account.

If a step fails or needs a decision from me, stop and ask.
```
