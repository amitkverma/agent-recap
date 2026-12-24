# Agent Recap

Agent Recap shows how a branch came to be: the conversations with a coding agent, and the changes they produced.

## Language

**Session**:
One continuous conversation with a coding agent, made up of **Turns** in time order. It is either recorded live or recovered afterwards.
_Avoid_: Conversation, chat, transcript

**Turn**:
One prompt and everything the agent did in response. A turn that was stopped before its reply is still a turn, marked interrupted.
_Avoid_: Exchange, message, conversation turn

**Highlight**:
A named run of **Turns** that mattered to how the branch turned out, from the prompt that raised something to the one that settled it. Highlights never overlap.
_Avoid_: Milestone, key moment, session highlight

**Signal**:
A recorded fact that hints a **Turn** may belong in a **Highlight**, such as a failed test or a stopped agent. It never makes a highlight by itself.
_Avoid_: Trigger, event
