# A page can read the agents that it can ask, and then their names can be in a variable

Status: proposed (VC-784). It amends ADR 0010: how a page names the agent that it asks. The details are in `docs/design/page-question.md`, section 3.5, and in `docs/design/make-agent.md`, section 10.1.

A student makes a map game. An agent makes 「北境王國」 (ADR 0024), and the map must show one more country. When an agent deletes 「法國」, the country must go away. Before this decision, the rule was that a page writes the name of each agent as a text. `stage/agent.js` also had no function that gives the agents to a page. So a page that followed the rule could not ask an agent by a name that the Coding Agent did not know.

## The decision

- **A page gets the agent 清單 with `agent.list()` in `stage/agent.js`.** For each agent, it gets the name, the 用途, and if an agent made it. The call and the form of the answer are the same with both agent 來源.
- **The list has the agents that a page can ask, as far as the files of the project and of this computer say.** VCStage does not ask the platform, so the list needs no login.
- **A role that is always there keeps its name as a text in the page. A name that comes from the list can be in a variable.** The text tells VCStage which page uses which agent (ADR 0010). For a name from the list, no text can do this.
- **The line under the list of the agents leaves out a page that calls `agent.list()` directly.** This line tells the student which pages do not say their agent. For another page with a variable it stays, because the name can also come from another page. So its text says to write the name of a fixed role, and to leave a name from `agent.list()`.
- **The list does not change by itself.** A page asks again when it wants a new one. VCStage does not say when a page must do this.
- **Only the computer that runs VCStage gets the list,** as for `agent.ask` (ADR 0007).

## Considered options

- **Keep the rule that each name is a text.** Rejected: then the Coding Agent must change the page each time an agent comes or goes.
- **`agent.watch`, which calls the page when the list changes.** Not in this version: Vans asked for a small one. It can come later without a change of `agent.list`.
- **Ask the platform if each agent still works.** Rejected: the page would wait for it and would need a login. `agent.ask` already gives an error when an agent is gone.

## Consequences

- VCStage cannot say which agents a page asks with a name from the list. It still finds the names that the page writes as a text. The window of 刪除 says so (「看不出來」).
- When such a page also has a wrong variable in another place, VCStage does not remind the student.
- An agent that somebody deleted on the web page of Agent Builder can stay in the list. The page gets the usual error when it asks this agent.
- An agent can write the name and the 用途 of another agent. So a page shows them only as text.
