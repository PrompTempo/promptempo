<!-- Written by scripts/build_docs.py. Change the code or that script, not this file. -->

# Vibe types

A vibe type is four letters, each measured from your logs. It needs at least 20 prompts; below that it would be noise.

## The four letters

|  | Letter | Means | You get it when | Otherwise |
| --- | --- | --- | --- | --- |
| <img src="img/i-moon.svg" width="28" height="28" alt=""> <img src="img/i-sun.svg" width="28" height="28" alt=""> | **N** or **D** | Night or Day | 33% or more of prompts typed between 9 pm and 5 am | Day (D) |
| <img src="img/i-scroll-text.svg" width="28" height="28" alt=""> <img src="img/i-message-square.svg" width="28" height="28" alt=""> | **V** or **T** | Verbose or Terse | 140 or more characters in your median prompt | Terse (T) |
| <img src="img/i-plane.svg" width="28" height="28" alt=""> <img src="img/i-hand.svg" width="28" height="28" alt=""> | **A** or **H** | Autopilot or Hands-on | 12 or more tool calls per prompt | Hands-on (H) |
| <img src="img/i-route.svg" width="28" height="28" alt=""> <img src="img/i-zap.svg" width="28" height="28" alt=""> | **M** or **S** | Marathon or Sprint | 50% or more of prompts in sessions of 20+ prompts | Sprint (S) |

The cut-offs are the same for everybody and were picked by hand, not fitted to a group of people, so a type doesn't change because somebody else joined.

The dots on your card show how far you are from each line. Right next to it, one unusual week can flip a letter. If a tool doesn't record something, such as prompt lengths, that letter falls back to the second option and is marked "not recorded".

**A note on the third letter.** Tool calls per prompt says how much an agent does each time you speak. A long unattended run and a lot of small automatic steps both push it up.

## All 16 types

|  | Type | Code | In a line |
| --- | --- | --- | --- |
| <img src="img/type-NTAM.svg" width="28" height="28" alt=""> | [Ghost Shift](#ghost-shift) | `NTAM` | Three words at midnight, then the agents work until sunrise. |
| <img src="img/type-NTAS.svg" width="28" height="28" alt=""> | [Drive-By](#drive-by) | `NTAS` | Shows up late, drops one line, leaves with a finished branch. |
| <img src="img/type-NTHM.svg" width="28" height="28" alt=""> | [Night Mechanic](#night-mechanic) | `NTHM` | Short commands, both hands on the engine, long past bedtime. |
| <img src="img/type-NTHS.svg" width="28" height="28" alt=""> | [Bat Signal](#bat-signal) | `NTHS` | Quick fixes at hours when nobody should be fixing anything. |
| <img src="img/type-NVAM.svg" width="28" height="28" alt=""> | [Mad Scientist](#mad-scientist) | `NVAM` | Writes down the whole experiment, then lets it run all night. |
| <img src="img/type-NVAS.svg" width="28" height="28" alt=""> | [Midnight Architect](#midnight-architect) | `NVAS` | Full spec after dark. Hands off. Lights out. |
| <img src="img/type-NVHM.svg" width="28" height="28" alt=""> | [Insomniac Novelist](#insomniac-novelist) | `NVHM` | Long prompts, long sessions, long nights. |
| <img src="img/type-NVHS.svg" width="28" height="28" alt=""> | [Letter from 2 AM](#letter-from-2-am) | `NVHS` | One careful, very long message, and then bed. |
| <img src="img/type-DTAM.svg" width="28" height="28" alt=""> | [Air Traffic Control](#air-traffic-control) | `DTAM` | Clipped instructions, many planes, all of them landing. |
| <img src="img/type-DTAS.svg" width="28" height="28" alt=""> | [Fire and Forget](#fire-and-forget) | `DTAS` | Says it once and is already doing something else. |
| <img src="img/type-DTHM.svg" width="28" height="28" alt=""> | [Machinist](#machinist) | `DTHM` | Small precise adjustments, all day, until it fits. |
| <img src="img/type-DTHS.svg" width="28" height="28" alt=""> | [Sniper](#sniper) | `DTHS` | One line. One change. Done before the coffee cools. |
| <img src="img/type-DVAM.svg" width="28" height="28" alt=""> | [General Contractor](#general-contractor) | `DVAM` | Hands over the full blueprint and runs the site all day. |
| <img src="img/type-DVAS.svg" width="28" height="28" alt=""> | [The Delegator](#the-delegator) | `DVAS` | Writes a proper brief, trusts the team, goes to lunch. |
| <img src="img/type-DVHM.svg" width="28" height="28" alt=""> | [The Professor](#the-professor) | `DVHM` | Explains everything, checks everything, has office hours. |
| <img src="img/type-DVHS.svg" width="28" height="28" alt=""> | [The Editor](#the-editor) | `DVHS` | Detailed notes, quick passes, strong opinions. |

### Ghost Shift

<img src="img/type-NTAM.svg" width="48" height="48" alt="Ghost Shift">

**`NTAM`**: night, terse, autopilot, marathon

> Three words at midnight, then the agents work until sunrise.

- **Good at:** Gets a full workday out of the hours you're asleep
- **Watch out for:** Waking up to a very thorough answer to the wrong question
- **Opposite:** [The Editor](#the-editor)
- **One letter away:** [Air Traffic Control](#air-traffic-control), [Mad Scientist](#mad-scientist), [Night Mechanic](#night-mechanic), [Drive-By](#drive-by)

### Drive-By

<img src="img/type-NTAS.svg" width="48" height="48" alt="Drive-By">

**`NTAS`**: night, terse, autopilot, sprint

> Shows up late, drops one line, leaves with a finished branch.

- **Good at:** Nothing sits in your head overnight
- **Watch out for:** Branches you don't remember starting
- **Opposite:** [The Professor](#the-professor)
- **One letter away:** [Fire and Forget](#fire-and-forget), [Midnight Architect](#midnight-architect), [Bat Signal](#bat-signal), [Ghost Shift](#ghost-shift)

### Night Mechanic

<img src="img/type-NTHM.svg" width="48" height="48" alt="Night Mechanic">

**`NTHM`**: night, terse, hands-on, marathon

> Short commands, both hands on the engine, long past bedtime.

- **Good at:** You catch the problem while it's still small
- **Watch out for:** The fix that only made sense at 3 am
- **Opposite:** [The Delegator](#the-delegator)
- **One letter away:** [Machinist](#machinist), [Insomniac Novelist](#insomniac-novelist), [Ghost Shift](#ghost-shift), [Bat Signal](#bat-signal)

### Bat Signal

<img src="img/type-NTHS.svg" width="48" height="48" alt="Bat Signal">

**`NTHS`**: night, terse, hands-on, sprint

> Quick fixes at hours when nobody should be fixing anything.

- **Good at:** Fast, calm, gone
- **Watch out for:** Doing it every night and calling it on-call
- **Opposite:** [General Contractor](#general-contractor)
- **One letter away:** [Sniper](#sniper), [Letter from 2 AM](#letter-from-2-am), [Drive-By](#drive-by), [Night Mechanic](#night-mechanic)

### Mad Scientist

<img src="img/type-NVAM.svg" width="48" height="48" alt="Mad Scientist">

**`NVAM`**: night, verbose, autopilot, marathon

> Writes down the whole experiment, then lets it run all night.

- **Good at:** The plan is good enough to leave alone
- **Watch out for:** Ten pages of plan, one wrong assumption on page one
- **Opposite:** [Sniper](#sniper)
- **One letter away:** [General Contractor](#general-contractor), [Ghost Shift](#ghost-shift), [Insomniac Novelist](#insomniac-novelist), [Midnight Architect](#midnight-architect)

### Midnight Architect

<img src="img/type-NVAS.svg" width="48" height="48" alt="Midnight Architect">

**`NVAS`**: night, verbose, autopilot, sprint

> Full spec after dark. Hands off. Lights out.

- **Good at:** One message carries the whole job
- **Watch out for:** Nobody around to answer the question it comes back with
- **Opposite:** [Machinist](#machinist)
- **One letter away:** [The Delegator](#the-delegator), [Drive-By](#drive-by), [Letter from 2 AM](#letter-from-2-am), [Mad Scientist](#mad-scientist)

### Insomniac Novelist

<img src="img/type-NVHM.svg" width="48" height="48" alt="Insomniac Novelist">

**`NVHM`**: night, verbose, hands-on, marathon

> Long prompts, long sessions, long nights.

- **Good at:** Nothing gets lost, it's all written down
- **Watch out for:** The conversation outliving its usefulness
- **Opposite:** [Fire and Forget](#fire-and-forget)
- **One letter away:** [The Professor](#the-professor), [Night Mechanic](#night-mechanic), [Mad Scientist](#mad-scientist), [Letter from 2 AM](#letter-from-2-am)

### Letter from 2 AM

<img src="img/type-NVHS.svg" width="48" height="48" alt="Letter from 2 AM">

**`NVHS`**: night, verbose, hands-on, sprint

> One careful, very long message, and then bed.

- **Good at:** You think before you send
- **Watch out for:** Saving up everything for a single message
- **Opposite:** [Air Traffic Control](#air-traffic-control)
- **One letter away:** [The Editor](#the-editor), [Bat Signal](#bat-signal), [Midnight Architect](#midnight-architect), [Insomniac Novelist](#insomniac-novelist)

### Air Traffic Control

<img src="img/type-DTAM.svg" width="48" height="48" alt="Air Traffic Control">

**`DTAM`**: day, terse, autopilot, marathon

> Clipped instructions, many planes, all of them landing.

- **Good at:** Keeps a lot moving without much typing
- **Watch out for:** Losing track of which one is landing
- **Opposite:** [Letter from 2 AM](#letter-from-2-am)
- **One letter away:** [Ghost Shift](#ghost-shift), [General Contractor](#general-contractor), [Machinist](#machinist), [Fire and Forget](#fire-and-forget)

### Fire and Forget

<img src="img/type-DTAS.svg" width="48" height="48" alt="Fire and Forget">

**`DTAS`**: day, terse, autopilot, sprint

> Says it once and is already doing something else.

- **Good at:** No hovering
- **Watch out for:** Forgetting to look at what came back
- **Opposite:** [Insomniac Novelist](#insomniac-novelist)
- **One letter away:** [Drive-By](#drive-by), [The Delegator](#the-delegator), [Sniper](#sniper), [Air Traffic Control](#air-traffic-control)

### Machinist

<img src="img/type-DTHM.svg" width="48" height="48" alt="Machinist">

**`DTHM`**: day, terse, hands-on, marathon

> Small precise adjustments, all day, until it fits.

- **Good at:** Steady and hard to fool
- **Watch out for:** Doing by hand what an agent could do on its own
- **Opposite:** [Midnight Architect](#midnight-architect)
- **One letter away:** [Night Mechanic](#night-mechanic), [The Professor](#the-professor), [Air Traffic Control](#air-traffic-control), [Sniper](#sniper)

### Sniper

<img src="img/type-DTHS.svg" width="48" height="48" alt="Sniper">

**`DTHS`**: day, terse, hands-on, sprint

> One line. One change. Done before the coffee cools.

- **Good at:** Almost no waste
- **Watch out for:** Using a very large model to change one line
- **Opposite:** [Mad Scientist](#mad-scientist)
- **One letter away:** [Bat Signal](#bat-signal), [The Editor](#the-editor), [Fire and Forget](#fire-and-forget), [Machinist](#machinist)

### General Contractor

<img src="img/type-DVAM.svg" width="48" height="48" alt="General Contractor">

**`DVAM`**: day, verbose, autopilot, marathon

> Hands over the full blueprint and runs the site all day.

- **Good at:** Agents always know what done looks like
- **Watch out for:** Managing the plan instead of the result
- **Opposite:** [Bat Signal](#bat-signal)
- **One letter away:** [Mad Scientist](#mad-scientist), [Air Traffic Control](#air-traffic-control), [The Professor](#the-professor), [The Delegator](#the-delegator)

### The Delegator

<img src="img/type-DVAS.svg" width="48" height="48" alt="The Delegator">

**`DVAS`**: day, verbose, autopilot, sprint

> Writes a proper brief, trusts the team, goes to lunch.

- **Good at:** The brief is clear, so the work is too
- **Watch out for:** Coming back from lunch to a surprise
- **Opposite:** [Night Mechanic](#night-mechanic)
- **One letter away:** [Midnight Architect](#midnight-architect), [Fire and Forget](#fire-and-forget), [The Editor](#the-editor), [General Contractor](#general-contractor)

### The Professor

<img src="img/type-DVHM.svg" width="48" height="48" alt="The Professor">

**`DVHM`**: day, verbose, hands-on, marathon

> Explains everything, checks everything, has office hours.

- **Good at:** You understand everything that ships
- **Watch out for:** Explaining it one more time instead of trusting it
- **Opposite:** [Drive-By](#drive-by)
- **One letter away:** [Insomniac Novelist](#insomniac-novelist), [Machinist](#machinist), [General Contractor](#general-contractor), [The Editor](#the-editor)

### The Editor

<img src="img/type-DVHS.svg" width="48" height="48" alt="The Editor">

**`DVHS`**: day, verbose, hands-on, sprint

> Detailed notes, quick passes, strong opinions.

- **Good at:** Feedback an agent can actually use
- **Watch out for:** Rewriting work that was already fine
- **Opposite:** [Ghost Shift](#ghost-shift)
- **One letter away:** [Letter from 2 AM](#letter-from-2-am), [Sniper](#sniper), [The Delegator](#the-delegator), [The Professor](#the-professor)

## Seeing yours

```
pt me                  # all time
pt me --range 30d      # just lately: types can drift
pt flex                # make the card
```
