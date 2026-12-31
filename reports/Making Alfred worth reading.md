# Making Alfred worth reading

Why phase 58 looks the way it does. Read 2026-12-30/31. The studies below are
adjacent: none tested a personal assistant inside a task app, so they steer the
design and prove nothing about it.

## What the reading suggested

| Question | What it points to | Source |
|---|---|---|
| Should an assistant speak first? | Persistent suggestions were found annoying; when and how often matters as much as what | [arXiv 2410.04596](https://arxiv.org/pdf/2410.04596) |
| What should it say when it does? | Concrete information was preferred; generic offers read as interruption | [arXiv 2512.06721](https://arxiv.org/pdf/2512.06721) |
| Is its state clear? | Not knowing what the assistant is doing disrupts the work | [arXiv 2502.18658](https://arxiv.org/pdf/2502.18658) |
| How often? | Batching notifications into three a day lowered stress; switching them all off raised anxiety | [Fitz et al. 2019](https://scholars.duke.edu/publication/1402953) |
| How long? | Shorter messages got more replies | [Behavioral Scientist](https://behavioralscientist.org/when-writing-for-busy-readers-less-is-more/) |
| More rules in the prompt? | The more instructions a model carries, the more it misses | [IFScale, arXiv 2507.11538](https://arxiv.org/abs/2507.11538) |
| How independent? | Autonomy is its own setting, separate from ability: low stakes alone, high stakes ask | [arXiv 2506.12469](https://arxiv.org/abs/2506.12469), [Smashing Magazine](https://smashingmagazine.com/2026/02/designing-agentic-ai-practical-ux-patterns/) |

## What it became

1. Unasked messages are few, short, and made of facts and names.
2. The next step is a button. A question the person must type an answer to is a cost.
3. Acting alone is opt-in, small, announced, and undoable.
4. The prompt is short, and anything code can guarantee is not left to the prompt.

## Web search on Gemini keys (checked 2026-12-31)

Google's [pricing page](https://ai.google.dev/gemini-api/docs/pricing) lists
search grounding for `gemini-3.1-flash-lite` as not available on the free tier.
On the paid tier there is a monthly free allowance, then a charge per query. So
the tool is offered, tried once, and withdrawn if the key refuses. The same
model is scheduled to shut down on 7 May 2027
([deprecations](https://ai.google.dev/gemini-api/docs/deprecations)).
