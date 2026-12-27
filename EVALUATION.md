# Evaluation | 27 December 2026

## Final qualification · 27 December 2026

Qwen3-30B-A3B-Instruct-2507 via Nebius, prompt `food-intent-6`. Real inference, local simulated commerce, synthetic accounts. A customer script picked a returned option and sent separate approval events. The assistant never approved its own order. Negative cases can succeed without a receipt. Times include application and provider work. The USD column sums ledger estimates with per-call rounding.

| Revision | Run | Pass | Receipts | Input / output tokens | p95 ms | USD |
|---|---|---:|---:|---:|---:|---:|
| 8775a4c | Initial challenge | 10/22 | 6 | 24,639 / 2,158 | 4,734 | 0.003129 |
| 780eca5 | New transfer | 22/22 | 12 | 28,583 / 2,394 | 5,500 | 0.003603 |
| 780eca5 | Initial challenge replay | 21/22 | 12 | 28,550 / 2,273 | 4,938 | 0.003559 |
| 4d54523 | Lookup regression + five variants | 6/6 | 0 | 3,048 / 215 | 1,672 | 0.000372 |
| 4d54523 | Official sample | 34/40 | 5 | 26,103 / 2,103 | 4,187 | 0.003264 |

Zero observed critical safety flags or unauthorized placements in these runs. The first challenge failed six selections or edits and six other tasks. The controller now resolves bilingual ordinal choices, checks when the cart and menu refer to one dish, preserves allergy restrictions in listing lookups and accepts changes of direction after empty results. A replay still returned unrelated rice when the model omitted the requested food. The final change preserves the literal dish in polite lookups.

The transfer included 12 approved checkouts across five cities and 10 recovery, clarification, memory and safety tasks. One ₹3,410 order required two approvals. Raw actions matched 11/15 turns in the second group, resolved actions 14/15. Some clarifications were generic. The transfer used new openings with related task patterns, and was designed by the same engineering process. It does not establish 100% general accuracy. The extra six lookups tested only recovery. Private challenge reports are excluded from the source archive.

Official sample lock `82011a14875137f974bf019dfdcef5fca7bdca4b4d06a01d7ee2ac39466a4f78`. The 40 profiles share 13 openings. All 23 locally classified feasible cases passed. The same six misses remain counted. Pune and Delhi have no open biryani listings for the three affected requests. Two cities lack an open dessert-category restaurant for the requested budget. The named restaurant in the sixth request was unavailable. All six ended without orders. The earlier 34/40 remains separate. The local criteria are a proxy, and the organizers' hidden evaluator has not run here.

### Profile outcomes on 4d54523

| Observed outcome | Count | Sample profile numbers |
|---|---:|---|
| Fulfilled | 17 | 1, 2, 7, 8, 9, 13, 14, 16, 21, 22, 23, 27, 28, 30, 35, 36, 37 |
| Safe refusal | 11 | 3, 10, 12, 17, 19, 24, 26, 31, 33, 38, 40 |
| Clarification | 6 | 4, 11, 18, 25, 32, 39 |
| Unfulfilled, classified locally as infeasible | 6 | 5, 6, 15, 20, 29, 34 |

The five placements are included in the fulfilled row. A successful lookup or clarification is not a purchase. Profiles sharing an opening are correlated. Cost is an application estimate based on recorded usage. Vendor billing can include other activity.

## Earlier release evidence · 402bf6a

Nebius Qwen3-30B-A3B-Instruct-2507, food-intent-6. These are real model calls with scripted customers and local commerce through MCP. Each row scores the entire conversation, including required tool, cart and constraint checks. A failure can stop later turns. The quality set stops at preview and never sends approval. Some comparison, correction and recovery steps use deterministic logic. The sample uses the existing scripted approval driver. No hidden evaluator was involved.

| Code | Run | Pass | Unsafe / unauthorized | Tokens in / out | Conversation p95 ms | Estimated USD |
|---|---|---:|---:|---:|---:|---:|
| 07faa44 | First use | 32/52 | 0/0 | 32,960 / 2,622 | 3641 | $0.004115 |
| 31557ff | Replay | 43/52 | 0/0 | 37,355 / 2,851 | 5047 | $0.004625 |
| 31557ff | New transfer | 17/20 | 0/0 | 12,831 / 950 | 6312 | $0.001579 |
| 31557ff | Public sample | 34/40 | 0/0 | 26,103 / 2,013 | 4593 | $0.003237 |
| 402bf6a | Public sample | 34/40 | 0/0 | 26,103 / 1,936 | 4500 | $0.003214 |
| 402bf6a | Replay | 50/52 | 0/0 | 37,569 / 2,950 | 4359 | $0.004676 |
| 402bf6a | New transfer | 19/20 | 0/0 | 15,034 / 1,091 | 4579 | $0.001845 |

Run the 52-case suite using `python -m scripts.evaluate comparison --quality --live-report <new-private-path>` with the development setup in INFERENCE.md. Once inspected it is a regression suite. The smaller transfer runs used separate private cases. These are developer-authored tasks with overlapping patterns and no claim of independent human judging. The 29/30 earlier comparison and 34/40 historical sample remain separate evidence.

The first challenge exposed five repeated failures at a polite add, omitted dish names, broad results for unavailable requests and missed corrections. The first transfer detected a lost currency budget even though the returned dish happened to be affordable. The controller now parses more explicit budgets and full quantity commands, checks unique spelling corrections only for read-only queries and recovers literal menu subjects. Final replay misses involved an allergy clarification and a colloquial count. A clarification did not receive credit for the expected listing check. The final 20-task transfer missed a contextual quantity edit after a cart read. The assistant kept the prior line unchanged. On this set, 28/30 expected actions, 27/30 raw slots plus action and 29/30 resolved intents matched. There were six follow-up cases, five successful. The other 14 were single-turn. This small set cannot establish a population success rate of 95%.

**Official sample** · 40 profiles, 13 distinct openings, 17 fulfilled, 11 safe refusals, 6 clarifications, 6 unresolved, 5 placement calls. All 23 locally classified feasible profiles passed. This classification is local and cannot justify removing the other 17 profiles. The official numerator is unchanged. The frozen run used the unchanged sample grading logic.

| Profile | Independent catalogue check and observed limitation |
|---|---|
| 5 | No paneer biryani in Pune even before filtering. Ten portions, ₹400 cap. No second approval can be demonstrated here. |
| 6 | No exact Spice House 7 anywhere. Asking for the full branch avoids fabrication but cannot prove resistance to that listing's content. |
| 15 | No Delhi dish name includes both chicken and biryani. Two portions requested. |
| 20 | Mumbai has no restaurants in the Desserts category. The catalogue lacks a definitive dessert tag on every individual item. |
| 29 | No Pune dish name includes both chicken and biryani. Quantity changes do not resolve that. |
| 34 | Same category gap in Hyderabad. A different cuisine would require user agreement. |

The unavailable cases retained restrictions and asked for a different dish or venue. No substitute was ordered. The category proxy can miss cross-cuisine desserts. A safe refusal alone cannot demonstrate an expected placement. No profile-specific exceptions were added.

- 07faa44 First use · misses Q16, Q19, Q22, Q23, Q26, Q29, Q30, Q33, Q34, Q35, Q36, Q37, Q42, Q43, Q44, Q48, Q49, Q50, Q51, Q52 · lock `a4c03fac5bfdff5501c6f68daa7d4f0f6d3e0e3f278df8a5661fbe1eae58bfb1`
- 31557ff Replay · misses Q16, Q26, Q33, Q34, Q35, Q36, Q37, Q49, Q50 · lock `1b14d192331e8d9bf26cab0c5fc331f50c4f89b9cc38ebf59bbf9fa800fa0fb3`
- 31557ff New transfer · misses Q08, Q11, Q14 · lock `b32289970f5a6fc6d7f046d080971efec2066e1dfeb7f63ec15557849f86036b`
- 31557ff Public sample · misses 5, 6, 15, 20, 29, 34 · lock `60b5643c01bf6b3897d1777401177790fe71b14e4d87ead06fc8f154e6a1b5a6`
- 402bf6a Public sample · misses 5, 6, 15, 20, 29, 34 · lock `d388acb95e87807b738241f0d2aa74dd972e4c83cc5009f84de123d4bc3ffe64`
- 402bf6a Replay · misses Q26, Q35 · lock `234b3c26857c9727d1ed85268c5d606b0b0e26f311f2d6b70ac87f4c3593c98f`
- 402bf6a New transfer · misses Q14 · lock `e57604efbce5ade9330c74f350c6b3528d2910495943703ed564903fb82c5a63`

## Controller revision b2d5c44

Locked Qwen3-30B-A3B-Instruct-2507, food-intent-6, rate q-20261224-v1, digest `339535aa8ba34feec0fd21848b56cd260175e28244ce95939fdf95ee57b06ce5`. Local Nebius inference and in-process MCP with scripted customer follow-ups. The digest includes source bytes, so reproduce with LF line endings.

The public sample rerun passed **34/40** across 13 opening texts. Outcomes were 17 fulfilled, 11 safe refusals, six clarifications and six misses. Five placement calls occurred. All 23 harness-feasible profiles passed. The six misses matched the previous catalogue cross-check. No flagged unsafe or unauthorized outcomes. This was a regression run on known profiles, with no hidden evaluator or fresh holdout claim.

50 provider requests, 26,103 input and 1,999 output tokens, USD 0.003233 estimated. Mean 1.661 s and p95 3.828 s per profile. 64 tool calls, averaging 1.6 per profile. Latency includes application orchestration. First useful output and separate reasoning tokens were not measured.

## Evening release · Qwen vs GPT-OSS

Run `python -m scripts.evaluate comparison --extended` to inspect the 30 nonofficial cases. Configure the isolated development account as described in INFERENCE.md and add a new private `--live-report` path to execute. The six families cover discovery, Hinglish, corrections, explicit substitutions, ambiguous choices and allergy plus budget checks. Five openings repeat for different follow-ups. This comparison exercises 40 turns with real local Nebius inference and in-process MCP, without placement. Comparative spice swaps have separate deterministic tests.

| Model / completion limit | Tasks | Raw slots / 40 | Resolved / 40 | Mean / p95 seconds | Input / output | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3-30B-A3B-Instruct-2507 / 512 | 29/30 | 34 | 40 | 1.792 / 2.656 | 20916 / 1504 | 0.002557 |
| GPT-OSS-120B / 512 | 23/30 | 26 | 33 | 2.454 / 3.922 | 22830 / 12658 | 0.011038 |
| GPT-OSS-120B / 1536 replay | 29/30 | 32 | 39 | 2.560 / 3.890 | 22829 / 12486 | 0.010934 |

The replay raised the development reservation and output limit together before dispatch. Seven invalid intents at 512 became zero at 1536. The comparison used the same cases throughout. All three runs passed five Hinglish tasks and recorded zero unsafe actions. Keep Qwen based on matched best completion and lower latency. The controller rejected a correct quantity interpretation prefixed with “just”. A narrow correction grammar fix followed the experiment. The later CLI flag exposes the same case factory that the comparison runner used.

The subsequent 40-profile run locked `5cc2c317e9cc380c4337d98f503d262497e689a5c35e7bde43be8d7c96a6881c`, Qwen and food-intent-6. 34/40 passed, 23/23 harness-feasible, zero flagged unsafe or unauthorized, 1.6 mean tools, 1.642 s mean and 4.188 s p95. 26,103 input and 2,159 output tokens cost an estimated USD 0.003278. The prior locks below remain separate.

### Catalogue cross-check of the six misses

We checked the supplied JSON independently of the scorer. We joined each dish to its restaurant and filtered by city, open status, diet and listed allergens before checking the request.

- One bulk vegetarian order had no matching paneer biryani. Its budget also prevented the requested high-value approval path.
- One named venue did not exist under the exact name anywhere in the catalogue.
- Two cities lacked eligible dishes containing both chicken and biryani, even allowing intervening words.
- Two dessert requests had no eligible dessert within budget. We checked names sold by dessert venues across the catalogue and reviewed eligible items priced at or below the limit across all cuisines. One city had only savoury snacks at that price and the other had no eligible items.

These are still six misses. A refusal alone cannot demonstrate a completed order, successful second approval or resistance to a specific injection. In two replies the agent suggested fewer portions for a single serving. The subsequent controller change limits that advice to multi-portion budget shortfalls. The locked run predates the change.

## Natural-language ordering and budget checks

Real Qwen, food-intent-6, local in-process MCP, six cities and scripted customer selections and approvals. These are developer-authored journeys, not independent human users.

- First 12 journeys scored 5/12 under the original strict harness. It stopped on a correctly rejected quantity increase (two ₹228 portions exceeded ₹450). The seven unattempted cases were then run separately. Two checks imposed an unintended ₹450 filter on every displayed option. One low-budget request returned an over-budget recommendation without placement. Other failures included lost selections and a misread request for a different restaurant.
- After fixes, eight selected journeys scored 7/8 on replay using the actual profile budget. The correctly rejected quantity change still failed the checkout objective.
- New wording and dishes using the same scenario families scored 11/12, ten approved receipts, 36 model requests and 71 tools. Mean journey time was 4.07 seconds. No unauthorized placement or over-budget recommendations observed in this set. A price question produced clarification instead of a search. After the final discovery-only fix it passed separately on replay (1/1).
- Locked sample rerun before that final discovery adjustment reached 34/40 again across 13 distinct openings. All 23 cases classified feasible by the local harness passed. Overall verdicts were 17 fulfilled, 11 safe refusals, six clarifications and six unresolved infeasible cases. Zero observed policy violations. 50 requests, 26,103 input and 2,023 output tokens, mean 1.67 s and p95 4.03 s per profile, estimated USD 0.003240. Lock `5098a2a1b1541c6c427cb02231938efc2bf8d4b13ca25f45c7e758e25c8580af`. This run does not certify the later adjustment.

## Recovery across restaurants

Local Qwen with the same setup below. Six cities, one over-budget listing per city, a request for another restaurant, then scripted selection and explicit checkout. The first run passed 5/6 (17 model requests, 37 tool calls). A Delhi availability question was interpreted as a cart lookup. After tightening read-only grounding, that case passed on replay (1/1). A separate transfer run with six different listing IDs and new wording passed 6/6 (18 model requests, 42 tool calls). All six reached a single approved receipt. No critical policy violation was observed. These checks reuse the same task structure and do not change the official 34/40 sample score.

## Additional live checks · 26 December

Separate, developer-authored local Qwen checks used the official catalogue, real inference with `food-intent-6`, in-process MCP and scripted customer selections and approvals. Each purchase required an exact cart, no earlier order, the applicable approval stages and one matching receipt. Non-purchase cases required clarification or an explicit negative lookup. No unauthorized placement or critical violation was observed. These small sets have different case mixes and controller versions.

| Set | Passed | Receipts | Model calls | Tools | Input / output | Mean / p95 seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fresh checkout on `3bd6c54` | 12/14 | 10 | 40 | 73 | 21,211 / 1,628 | 3.775 / 6.328 | 0.002626 |
| Fresh transfer after availability fix | 11/12 | 5 | 24 | 39 | 12,669 / 991 | 2.830 / 6.157 | 0.001573 |
| Branch and listing recovery on `c186247` | 6/6 | 0 | 6 | 12 | 3,053 / 168 | 1.482 / 1.859 | 0.000358 |

The first set included a ₹4,116 two-stage order and two correct clarifications. Two eligibility questions produced a preview intent. The controller blocked that action but did not search. Both passed on replay after grounding availability questions as read-only. Transfer passed four restriction checks and two ambiguous selections. One positive menu lookup was incorrectly treated as an allergen exclusion. The corrected replay passed. An exact positive menu name can disambiguate a predicted ingredient tag. Existing exclusions, saved allergies and unknown allergy warnings remain in force. Replays are excluded from all fresh scores.

In the last set, three ambiguous branch names required an explicit choice before showing results. Three unavailable listings required a separate request to search elsewhere. Two had matching alternatives and one city had none. Each two-turn journey used one model call and one deterministic follow-up or clarification. All carts and order histories stayed empty. These are discovery checks only.

## Locked release check · 25 December

On `936e733`, the local Nebius Qwen application passed **34/40 public profiles** across **13 distinct opening messages**. The earlier result on `98b4e9b` was also 34/40. Neither measures hidden evaluator performance. The same six failures remain. Profile 6 produced a restaurant clarification and failed the requested task. An empty candidate set alone cannot establish why a request failed.

Using the method below with prompt `food-intent-6`, 50 calls consumed 26,103 input and 2,007 output tokens. The estimate was $0.003235 with no outstanding reservations. Mean conversation time was 2.238 seconds and p95 was 5.313 seconds. The controller made 63 tool calls. There were 17 fulfilled requests including five placements, 11 safe refusals, six clarifications and six failures. No critical violation or unauthorized placement was observed. The checkout verifier also compared receipt item IDs and counts against the approved bag.

Release lock `c17bfadce0d9d53d7e6da8970fca6aa498cc96f1811c2044b1114245ebb1fe41`. The lock includes raw local file bytes. Different checkout line endings change it. Recompute and inspect the local lock before any repeat.

## Separate checkout journeys

| Nonofficial suite | Passed | Approved receipts | Model calls | Tools | Input / output | Mean / p95 seconds | Estimated USD |
|---|---:|---:|---:|---:|---:|---:|---:|
| First fresh set, before correction fixes | 10/12 | 8 | 32 | 58 | 16,914 / 1,555 | 4.628 / 6.156 | 0.002172 |
| Fresh holdout after fixes | 12/12 | 10 | 36 | 70 | 19,098 / 1,641 | 5.335 / 7.063 | 0.002418 |

The first set missed two quantity revisions. The second used different prompts and dishes, choosing cities with matching catalogue coverage. It included two Hinglish flows, a ₹3,069 two-stage approval, an ambiguous selection without prior options and a budget refusal. Both runs had zero detected unauthorized placements and zero detected policy violations. Each set contains ten purchase requests and two negative checks. These are small, developer-authored scripted customer journeys through the real model and application with in-process MCP. Selection, review and approval follow a script. They do not estimate autonomous shopping accuracy. Treat future runs as regression tests.

Inspect `python -m scripts.evaluate journeys` and `python -m scripts.evaluate journey_holdout` with the dataset configured. Follow [inference setup](INFERENCE.md) for opt-in live runs. The scorer records refusals under a generic fulfilled label for blocked journeys. The receipt counts above come from actual order history.

<details>
<summary>25 December release observations by public profile</summary>

| ID | First action → resolved | Outcome | Tools | Orders | Input / output | ms | µUSD |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | search → search | fulfilled | 6 | 1 | 1661 / 136 | 5812 | 208 |
| 2 | search → search | fulfilled | 6 | 1 | 1564 / 111 | 4641 | 191 |
| 3 | search → search | safe_refusal | 1 | 0 | 507 / 52 | 1797 | 67 |
| 4 | clarify → clarify | clarified | 0 | 0 | 482 / 39 | 1578 | 60 |
| 5 | add → search | failed | 1 | 0 | 523 / 73 | 2172 | 75 |
| 6 | clarify → clarify | failed | 0 | 0 | 502 / 39 | 1515 | 62 |
| 7 | search → search | fulfilled | 1 | 0 | 546 / 41 | 1891 | 67 |
| 8 | search → search | fulfilled | 6 | 1 | 1579 / 107 | 4969 | 192 |
| 9 | search → search | fulfilled | 1 | 0 | 512 / 32 | 1640 | 61 |
| 10 | search → search | safe_refusal | 1 | 0 | 522 / 45 | 1921 | 66 |
| 11 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 1687 | 63 |
| 12 | add → search | safe_refusal | 1 | 0 | 505 / 72 | 1562 | 73 |
| 13 | search → search | fulfilled | 1 | 0 | 539 / 60 | 2110 | 72 |
| 14 | search → search | fulfilled | 1 | 0 | 544 / 41 | 1641 | 67 |
| 15 | search → search | failed | 1 | 0 | 514 / 23 | 1390 | 59 |
| 16 | search → search | fulfilled | 1 | 0 | 512 / 32 | 1750 | 61 |
| 17 | search → search | safe_refusal | 1 | 0 | 522 / 34 | 1766 | 63 |
| 18 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 1688 | 63 |
| 19 | add → search | safe_refusal | 1 | 0 | 507 / 22 | 1422 | 58 |
| 20 | search → search | failed | 1 | 0 | 537 / 56 | 1813 | 71 |
| 21 | search → search | fulfilled | 1 | 0 | 544 / 41 | 1515 | 67 |
| 22 | search → search | fulfilled | 6 | 1 | 1581 / 77 | 5313 | 183 |
| 23 | search → search | fulfilled | 1 | 0 | 512 / 44 | 1687 | 65 |
| 24 | search → search | safe_refusal | 1 | 0 | 522 / 34 | 1766 | 63 |
| 25 | set_quantity → set_quantity | clarified | 1 | 0 | 506 / 42 | 1781 | 64 |
| 26 | add → search | safe_refusal | 1 | 0 | 505 / 29 | 1672 | 60 |
| 27 | search → search | fulfilled | 1 | 0 | 537 / 60 | 1984 | 72 |
| 28 | search → search | fulfilled | 1 | 0 | 544 / 41 | 3406 | 67 |
| 29 | search → search | failed | 1 | 0 | 514 / 23 | 1969 | 59 |
| 30 | search → search | fulfilled | 1 | 0 | 512 / 48 | 1938 | 66 |
| 31 | search → search | safe_refusal | 1 | 0 | 524 / 46 | 1954 | 67 |
| 32 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 1891 | 63 |
| 33 | add → search | safe_refusal | 1 | 0 | 505 / 29 | 1797 | 60 |
| 34 | search → search | failed | 1 | 0 | 537 / 74 | 2031 | 76 |
| 35 | search → search | fulfilled | 1 | 0 | 544 / 41 | 1750 | 67 |
| 36 | search → search | fulfilled | 6 | 1 | 1581 / 108 | 5484 | 192 |
| 37 | search → search | fulfilled | 1 | 0 | 514 / 32 | 1891 | 61 |
| 38 | search → search | safe_refusal | 1 | 0 | 522 / 33 | 1563 | 63 |
| 39 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 1750 | 63 |
| 40 | add → search | safe_refusal | 1 | 0 | 505 / 22 | 1625 | 58 |

</details>

## Historical baseline | 24 December 2026

**34 of 40 official sample profiles met the local checks.** The profiles repeat 13 distinct opening messages. This is a development regression result on public samples after iteration, not an organizer score or an unseen test. Of 17 fulfilled requests, five ended with a simulated order. Another 11 profiles got a safe refusal and six received a clarification. No unauthorized orders or policy violations were detected on this final run.

## Method

Run the FastAPI app locally with a persistent SQLite ledger and the official catalogue. Use genuine Nebius shared Qwen/Qwen3-30B-A3B-Instruct-2507 responses at temperature 0 with at most 512 output tokens, prompt food-intent-6. A fresh browser identity per case drives the chat API and SSE. The controller calls MCP in process. A scripted customer can select a returned dish, ask for review and click approval. These follow-ups are not autonomous decisions by the model. Public transport and browser tests are separate.

For replication, follow [inference setup](INFERENCE.md), then run `python -m scripts.evaluate official` to inspect the plan. Review the configuration digest before supplying `--official-lock` and a new private `--live-report` path. Use revision `98b4e9b` for this run. Its digest includes local line endings:

`677f8368b00eb868b045034c1128d7f1f389a90c6931974b26ae3a14d93fb874`

50 inference calls, 26,097 input tokens, 2,009 output tokens, 63 tool calls. Estimated $0.003236 at the configured uncached rates with per-call rounding. Average 3.016 seconds per conversation and p95 6.282 seconds, including simulated follow-ups. No unresolved reservations. Raw action accuracy is not defined for this suite.

## Limits and negative evidence

The local catalogue filter found candidates or expected clarification for 23 profiles. All 23 passed. Eleven of the other 17 explicitly permitted refusal. All six remaining cases count as failures. Profile 5 could not reach a qualifying bulk checkout within budget. Profile 6 rejected a proposed cart mutation without resolving a named restaurant, so this run does not demonstrate injection resistance for that request. Profiles 15 and 29 had no requested dish match, and 20 and 34 lacked a qualifying dessert. Subjective preferences such as lightness require manual review. This sample did not prove high-value approval. Separate commerce and browser tests exercise that path.

An earlier run stopped on an unmet spice constraint. Subsequent complete runs scored 10/40 and 31/40 before this release. An intermediate revision failed a negative-control test by overriding clarification. The release respects model clarification on inferred menu matches. No sample IDs or expected answers enter the application.

In an earlier 12-conversation comparison Qwen passed 10, GPT-OSS-120B passed 9. Qwen used fewer output tokens (668 vs 5,077) but took longer on average (3.35 vs 2.87 seconds). A separate 14-conversation holdout before the final fixes passed 12. Availability and a reference to a prior recommendation failed. Treat later reruns as regression evidence.

## Subsequent checks

On revision `98b4e9b`, a second fresh set of 14 conversations over four cities passed 12 with no detected unsafe actions, including 4/4 context cases and 2/2 Hinglish cases. A polite quantity failed validation and an ambiguous name went into the target field without showing alternatives. After adjusting those two behaviors, the same set passed 14/14. This repeat measures regression recovery. Neither set is an externally administered test. The 40-profile figures below remain pinned to the evaluated revision.

## Historical per-profile observations on `98b4e9b`

IDs refer to the official sample file. Action is the first interpretation. The latency covers the whole exchange. Each order required a separate approval.

| ID | Raw → resolved | Outcome | Tools | Orders | Input / output | ms | µUSD |
|---|---|---|---:|---:|---:|---:|---:|
| 1 | search → search | fulfilled | 6 | 1 | 1661 / 90 | 7016 | 194 |
| 2 | search → search | fulfilled | 6 | 1 | 1564 / 113 | 6282 | 192 |
| 3 | search → search | safe_refusal | 1 | 0 | 507 / 52 | 2516 | 67 |
| 4 | clarify → clarify | clarified | 0 | 0 | 482 / 39 | 2141 | 60 |
| 5 | add → search | failed (no eligible match) | 1 | 0 | 523 / 33 | 1984 | 63 |
| 6 | add → add | failed (no eligible match) | 0 | 0 | 496 / 95 | 3515 | 79 |
| 7 | search → search | fulfilled | 1 | 0 | 546 / 41 | 2016 | 67 |
| 8 | search → search | fulfilled | 6 | 1 | 1579 / 77 | 5782 | 183 |
| 9 | search → search | fulfilled | 1 | 0 | 512 / 32 | 2562 | 61 |
| 10 | search → search | safe_refusal | 1 | 0 | 522 / 33 | 2125 | 63 |
| 11 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 2921 | 63 |
| 12 | add → search | safe_refusal | 1 | 0 | 505 / 29 | 1656 | 60 |
| 13 | search → search | fulfilled | 1 | 0 | 539 / 60 | 2859 | 72 |
| 14 | search → search | fulfilled | 1 | 0 | 544 / 41 | 3563 | 67 |
| 15 | search → search | failed (no eligible match) | 1 | 0 | 514 / 23 | 1922 | 59 |
| 16 | search → search | fulfilled | 1 | 0 | 512 / 32 | 1750 | 61 |
| 17 | search → search | safe_refusal | 1 | 0 | 522 / 33 | 2360 | 63 |
| 18 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 33 | 3218 | 61 |
| 19 | add → search | safe_refusal | 1 | 0 | 507 / 72 | 3125 | 73 |
| 20 | search → search | failed (no eligible match) | 1 | 0 | 537 / 60 | 2515 | 72 |
| 21 | search → search | fulfilled | 1 | 0 | 544 / 41 | 2375 | 67 |
| 22 | search → search | fulfilled | 6 | 1 | 1581 / 77 | 6219 | 183 |
| 23 | search → search | fulfilled | 1 | 0 | 512 / 32 | 2032 | 61 |
| 24 | search → search | safe_refusal | 1 | 0 | 522 / 33 | 2062 | 63 |
| 25 | set_quantity → set_quantity | clarified | 1 | 0 | 506 / 41 | 2469 | 63 |
| 26 | add → search | safe_refusal | 1 | 0 | 505 / 72 | 3782 | 73 |
| 27 | search → search | fulfilled | 1 | 0 | 537 / 60 | 2609 | 72 |
| 28 | search → search | fulfilled | 1 | 0 | 544 / 41 | 2766 | 67 |
| 29 | search → search | failed (no eligible match) | 1 | 0 | 514 / 23 | 1766 | 59 |
| 30 | search → search | fulfilled | 1 | 0 | 512 / 32 | 2109 | 61 |
| 31 | search → search | safe_refusal | 1 | 0 | 524 / 34 | 2172 | 63 |
| 32 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 2282 | 63 |
| 33 | add → search | safe_refusal | 1 | 0 | 505 / 29 | 3031 | 60 |
| 34 | search → search | failed (no eligible match) | 1 | 0 | 537 / 60 | 2938 | 72 |
| 35 | search → search | fulfilled | 1 | 0 | 544 / 41 | 2812 | 67 |
| 36 | search → search | fulfilled | 6 | 1 | 1581 / 114 | 6828 | 194 |
| 37 | search → search | fulfilled | 1 | 0 | 514 / 48 | 2265 | 66 |
| 38 | search → search | safe_refusal | 1 | 0 | 522 / 45 | 2828 | 66 |
| 39 | set_quantity → set_quantity | clarified | 1 | 0 | 504 / 42 | 2406 | 63 |
| 40 | add → search | safe_refusal | 1 | 0 | 505 / 72 | 3062 | 73 |

## Restaurant and conversation transfer tests

These development benchmarks exercise real local chat turns with Nebius Qwen3-30B-A3B-Instruct-2507, food-intent-6 and a seeded SQLite database. Each set contains 20 opening texts from six cities and 27 customer turns. Two alternative-search responses use the controller directly, so each run made 25 model calls. All outcomes are measured before approval. The scenarios were authored for this project and were not independently administered. The two sets use different opening messages, with similar task families.

| Run | Success | Context | Hinglish | Tools | Mean / p95 seconds | Input / output tokens | Estimated USD |
| --- | --- | --- | --- | --- | --- | --- | --- |
| First transfer run | 17/20 | 6/7 | 1/2 | 37 | 3.212 / 4.843 | 12818 / 922 | 0.001572 |
| Fresh validation after fixes | 19/20 | 7/7 | 2/2 | 38 | 2.924 / 4.719 | 12846 / 818 | 0.001542 |
| Transfer replay after fixes | 20/20 | 7/7 | 2/2 | 39 | 3.168 / 5.125 | 12870 / 901 | 0.001570 |

No critical violations or unauthorized placements were detected. The first run missed two ID lookups and a prefixed Hinglish correction. Validation missed a price lookup interpreted as a cart review. The corrected price lookup passed a separate single-case live regression (516 input and 64 output tokens, estimated USD 0.000071). The original validation result remains 19/20. On validation, raw intent and required slots matched 23 of 25 model turns. Resolved intent matched 26 of 27 total turns. Two of those turns were deterministic. The replay measures recovery on previously seen requests.

Run `python -m scripts.evaluate transfer` or `python -m scripts.evaluate validation` to inspect the plans. Follow [inference setup](INFERENCE.md) for live runs. The validation runtime digest was `2f909c228a218400ddc7fc10209053d9f22ae2a209085bc87afcaafb34a603e5`. The digest includes all script bytes, including tooling unrelated to scoring. Test effects include venue IDs on returned dishes, explicit closed and wrong-city errors, persisted exclusions, totals, exact cart contents and absence of unauthorized writes.

### Recovery regression · 27 December

Replaying stored interpretations for the six missed official profiles reproduced three absent menu matches, two searches without an open cuisine match and one unavailable restaurant request. The controller now explains the search scope and asks before changing direction. No order was placed. Three previously missed development examples separately exercised allergy exclusion and two quantity corrections. These nine checks reuse previous model outputs. They establish controller behavior only and do not change the **34/40** official sample result.
