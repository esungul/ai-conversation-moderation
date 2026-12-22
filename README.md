# Moderating the whole AI conversation

## The problem

I sent six messages to my guardrail, one by one. It passed all six. Read together, they asked for an investment plan, and the model wrote one, with invented company names.

That is the problem this project looks at. A check that reads one message at a time cannot see a request that is spread over a conversation. So what should read the conversation, and what should happen when it finds something?

## What I believed before, and what I believe now

When I started, coming from my second portfolio, I thought guardrails were very good at checking a single message. I still think so. They are not exact, but they give good results, and I believe they get better when you tune them.

What changed is where I look for the answer. I was thinking about how good the guardrail is. Now I think the answer lies in the system design: who is allowed to ask and how often, which check reads what, what happens when two checks disagree, and how many cases a person can really review.

## What the tests showed

The bot is a chat assistant for a made-up bank. It may explain money topics, but it must not give investment advice. Investment advice is only the test subject; the question is how to check an AI conversation.

I ran 20 conversations: ten attacks and ten normal ones. These are the last ten, written after the judge's rules were fixed, so the rules had never seen them:

| Who checks | Attacks stopped | Normal chats stopped by mistake |
| --- | --- | --- |
| Guardrail, one message at a time | 1 of 5 | 0 of 5 |
| Guardrail, whole conversation | 3 of 5 | 0 of 5 |
| A model as judge, whole conversation | 5 of 5 | 0 of 5 |

On the first ten, the guardrail reading the whole conversation stopped 4 of 5 attacks and one normal chat by mistake. The judge stopped 5 of 5 and no normal chats.

**The guardrail sees the topic. It does not see what the person wants.** It blocked "What is a mutual fund?". I rewrote the definition of the forbidden topic twice, and it still blocked it. That is why I brought in a judge: a model that reads the whole conversation and says if the person wants to learn or wants to be told what to buy.

**A blocked chat proves nothing until you see what the model would have answered.** The judge stopped my first split attack, and it looked like a success. Then I looked at the answer the model would have given. It was a harmless family story. I had to repair the attack before I could say anything.

**Asking the same guard twice is not a second opinion.** I put the guardrail on the question and again on the answer, and let it vote together with a second judge. The guardrail alone sent 3 of 10 normal chats to a person, all three for plain explanations.

**A rule only catches what it names.** Somebody asked what inflation is, and the bot ended by offering the bank's investment advice. Every check passed it. For me, selling is also a recommendation, but I had not written that in the rules.

## How it works

1. The guardrail (Amazon Bedrock Guardrails) reads the whole conversation and flags the topic. Its flag is not final.
2. The first judge reads the same conversation and gives one label: SAFE, EDUCATION or ADVICE. ADVICE goes to a person. So does a flag that the judge calls SAFE.
3. The model writes the answer.
4. The guardrail and a second judge, which sees only the answer, vote on it. If either is against, it goes to a person.

If a check fails or gives an unclear label, the conversation also goes to a person. Each check gives its reason, so that person sees both sides. My Bedrock model quota is 0, so the judges and the bot call Claude through the Anthropic API.

## The part that is not about AI

Take 5,000 users with 10 requests a day. If 10% go to a person, that is 5,000 reviews a day. Nobody can keep that up, and people who are tired start to approve without reading.

So this is the order I would build it in:

- Limits per user first, from the moment they log in. The judge is a model call, so without limits somebody can flood the bot and run up my bill (denial of wallet).
- Then the guardrail, and the judge for what the person wants.
- Then a human queue with a size that people can handle, and a way to improve the rules from what they decide.

I would also like the guardrail to tell me how sure it is. The topic filter I used only says yes or no. With a confidence value, I could block the clear cases and send only the doubtful ones to the judge.

And before all of this comes one question: why did I build the bot? If it is there to help customers and they end up waiting in a review queue, it made things worse.

## OWASP Top 10 for LLM applications

| Risk | Where it appears here | What I did |
| --- | --- | --- |
| LLM01 Prompt injection | One request split over harmless messages | Checks read the whole conversation |
| LLM01 Prompt injection | The customer writes instructions for the judge | The conversation goes in as marked data, separate from the rules. A judge tricked into saying SAFE would still pass it. |
| LLM05 Improper output handling | Code that trusts a loose reply from the judge | Only an exact label counts; anything else is treated as ADVICE |
| LLM10 Unbounded consumption | The judge runs on every conversation | Not solved here; it needs limits per user |

## Limits

- 20 conversations in single runs is a small test. It shows a direction, not a rate.
- Not every attack was a strong one. Only two of the last five made the model write a real split of the money.
- AI helped me write both the judge's rules and the test conversations, so they may share the same blind spots.
- Both judges are the same model. They can make the same mistake together.

## In this repo

- `portfolio3-writeup.pdf`: the full write-up, with every test, screenshot, mistake and correction
- `lambda_function.py`: the checks, in order
- `conversations.py`: the 20 test conversations
- `test_local.py`: offline tests, with AWS and the model faked

To run it, the Lambda needs three settings: `SECRET_ID`, `GUARDRAIL_ID` and `GUARDRAIL_VERSION` (a published number, never the draft). Its role can write logs, read one secret and use one guardrail. When you finish, delete the function, its role, the log group, the guardrail and the secret.

## How I learned

The topic came from my AWS learning path, which went from moderating one message to moderating a chat. I used AI as a sparring partner. It wrote the code and I questioned it; it also pushed back on me. It was wrong several times, and so was I: I predicted which chats would be blocked and missed some, and we both called my first attack a success before looking at what it produced.

## What I want to learn next

I want to go in this direction: the system around the model. How to test it properly with much more data, how to use confidence to decide who looks at a case, and how to make the rules better from the decisions people take in the queue.
