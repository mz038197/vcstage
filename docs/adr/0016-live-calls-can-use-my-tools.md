# 即時通話 can use 我的工具, and VCStage runs them

Status: accepted (VC-599). On 2026-12-25, Vans chose Realtime and one AI that uses tools by itself. Vans agreed to the other rules on 2026-12-26. The conversion of the words to traditional characters is a later decision, in a comment on VC-599. This ADR adds a function to ADR 0012 and another user of 我的工具 to ADR 0006. When this ADR names no difference, 即時通話 follows ADR 0015 (即時字幕).

The page of the student must be able to hold a spoken conversation, for example between a customer and a shopkeeper. The student writes who the AI is, and gives it tools. The router has an entry for this, `/v1/realtime` without `intent`. It accepts function tools, and the program on our side must run them. The ticket said that the page runs the tools. But a 我的工具 is a Python function on the student's computer. The page of the student cannot run it itself, so VCStage must run it.

## The decision

### The tools

- **A call can use two kinds of tools.** The page runs its own functions, for example to show the menu. VCStage runs 我的工具, for example 登記點心, with the same checks and the same limit of 30 seconds as for an agent. A function of the page also has 30 seconds. After that, VCStage no longer waits for it, but it cannot stop it.
- **In one 即時通話, the same call does not run again while the first one runs or waits.** The same call has the same tool and the same values. VCStage tells the AI that it did not run again. This is also true for a function of the page that runs longer than 30 seconds. So a person who wants two of the same at one time needs a tool with a value for the number. A new 即時通話 does not know about a tool that still runs.
- **The page names each tool that the call can use.** The AI cannot use a tool that the page did not name. So a new 我的工具 is not open to a call by itself.
- **The AI repeats what it heard, and waits for a yes, before it changes data.** It can hear 「四個」 in place of 「兩個」. VCStage adds this rule to the instructions of each call. The rule is an instruction to the AI, not a lock.
- **A tool that deletes data, or changes many rows, is not for a call.** The vcstage skill tells this to the Coding Agent. VCStage cannot see what a tool does, so it does not check this.

### The conversation

- **The AI speaks first,** so the user knows that the call works. The page can turn this off.
- **The user can interrupt the AI.** The page then stops the sound at once.
- **The page shows the words of both sides.** The page can turn this off. The words of the user cost extra.
- **When a call starts, 朗讀 in the same page stops.** 即時字幕 can run together with 朗讀, but two AI voices at the same time are hard to understand. A 朗讀 that already plays in another tab goes on. During a call, a new 朗讀 in the same VCStage gets `busy`.
- **In one VCStage, 即時字幕 cannot start during a call, and 語音輸入 gives no text,** because all three use the microphone. At the same address in one browser profile, 語音輸入 gets `busy` at its start. In other cases, it gets `busy` at its end if the call still runs then, as in ADR 0015.
- **VCStage changes the words of both sides to the traditional characters of Taiwan,** with `shell/taiwan.py`, as in ADR 0015. It changes only the words that it sends to the page as the words of the call. It does not convert the values and the results of the tools. When `opencc` is installed, it converts in each call that shows the words, because the fixed rules of each call tell the AI to speak Chinese of Taiwan, and `ai.call()` has no option for another language. This differs from ADR 0015. `ai.call()` also has no keywords, so the page cannot protect a name. We tried one real call before this change. All the words on the page were in traditional characters, and we saw no simplified ones. One call cannot show that they never come.
- **OpenAI finds the pauses of the user, not VCStage.** VCStage also does not limit the length of the sound that the page sends. Both differ from ADR 0015.
- **The page also says that the voice is an AI voice.** Next to the button, it says 「聲音會送到 AI 服務」, without 「轉成字幕」. While the microphone is on during the call, the example in `stage/ai.js` shows 「通話中」, and not 「正在聽」 as in ADR 0015. When the microphone goes off before the call ends, the example shows 「正在結束，麥克風已經關了。」. It does not ask the user to wait before they speak.

### The end

- **The router counts the time, not VCStage.** It ends a call after 15 minutes, or after 3 minutes without activity. It has no such limit for 即時字幕, so there VCStage counts.
- **A person has one call at a time, on all computers.** This is a rule of the router: a new call ends the old one when OpenAI takes the new one. In the same VCStage, a second call gets `busy` and the first one goes on.
- **A new call does not know the earlier one.**

### The model

- **The teacher chooses the model on the shelf 語音對話（Realtime） of the router.** We tell the teacher to put `openai@gpt-realtime-2.1-mini` first. With `openai@gpt-realtime-2.1`, new sound and the sound of the answers cost about three times as much, and cached sound about 1.3 times as much. The hands-on test could not show which model the router used. Also, one call cannot show how often the mini model uses the wrong tool, so we do not know this yet. If it often does, we ask Vans again.

## Considered options

- **Only functions of the page.** Rejected: the student would write 登記點心 a second time for the call.
- **All 我的工具 in each call.** Rejected: the voice can come from another person, and a tool can do all that the student can do on this computer.
- **A button on the page before each change of data.** Rejected: the user talks and does not look at the page all the time. The cost is that nothing forces the AI to ask.
- **GPT-Live with the agent of the student.** Not now: that is VC-596.

## Consequences

- A test of the router with the mini model cost a mean of US$0.044 for 2 minutes. At this rate, 15 minutes for each of 30 students cost about US$10. The real cost can be higher, because each answer sends the earlier conversation again.
- When the prompt log of the class session is on, the teacher can read the words of the AI. The words of the user are there when the AI service wrote them down. With `words: false`, it does not. The log also has the start of the values and of the result of each tool call, at most 200 characters each.
- When the class session ends, the router ends the call at its next check. It checks every 15 seconds. 即時字幕 can go on until its own limit.
- We expect that voices of other people in the classroom can interrupt the AI. The hands-on test did not check this. In this change, `SETUP.md` gets the advice to use headphones.
- On 2026-12-26, we made one real call with the live router and a fake microphone, on commit `c305184` of `feature/live-interpret`. It took about 1 minute. The call connected about 5.7 seconds after the click, and the AI spoke first. The microphone gave three sentences in Chinese, and the words of both sides were on the page. The AI repeated what it heard, and it used a 我的工具 only after the yes. The result of the tool was in the answer of the AI. After the hang-up, the reason of the end was `stopped`.
- That call did not test an interruption by the user, a lost connection or the time limits. We looked only at the text, so we did not check the accent of the AI.
- The conversion has the known errors of ADR 0015. For example, 「余先生」 becomes 「餘先生」. In a call, no keyword can prevent this. Without `opencc`, a call works, but the words are as the AI service gives them.
- The conversion does not look at the language. If the AI or the user speaks Japanese, for example, it can damage the characters. If `ai.call()` gets an option for another language later, we must also decide when VCStage converts.
