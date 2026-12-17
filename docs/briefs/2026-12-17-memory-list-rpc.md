# Brief: let the operator read who is in company memory

Date: 2026-12-17 · Owner repo: `mrcall-desktop` · Status: approved
(fresh review, 2026-12-17) · Plan:
[execution plan](../execution-plans/2026-12-17-memory-list-rpc.md)

## Intent

The owner wants to write to everyone who had a good relationship with
MrCall: customers, former customers, friends who used it for free, and
suppliers such as the accountant. Choosing that audience means reading what
the company memory knows about each person and company.

On 16 December the MrCall company memory held 2,394 records. 1,495 of them
are about people and companies: 769 state a person, 711 a company, 12 state
no kind and 3 state another kind. The rest are company facts, such as
prices and opening hours, and the personal working rules of each team
member.

Today the operator working outside Desktop can learn how many records
memory holds and can see the fifty most recently changed ones. It can ask
the engine's assistant about someone it can already name, one paid question
at a time. It cannot go through the whole memory, nor ask for people or
companies only. Without that, the audience has to be rebuilt from mailboxes
and the CRM, losing what memory already knows.

## Scope

- The operator can read, one portion at a time, every record about a person
  or a company in the memory of the company its profile belongs to, in
  full.
- The operator can ask for people only, companies only, or the full
  reading. The full reading also includes the records filed with people and
  companies that state another kind or no kind, each marked with what it
  states.
- Each reading reports how many records there are of each kind, and how
  many it held back because they are working rules, so the operator knows
  when it has read everything.
- The operator can tell before reading whether a given engine offers this.

## Out of scope

- Changing, merging, refiling or deleting anything in memory.
- Company facts and working rules.
- Deciding who had a good relationship with MrCall. That judgement belongs
  to whoever uses the list.
- The message, its recipients and the sending: the outreach itself.
- Offering this reading to AI assistants connected through Desktop's remote
  connection.
- Engines that have not been updated: they keep working as they do today.

## Constraints

- The operator sees nothing the profile owner may not already see, and
  nothing from another company's memory.
- Working rules never appear. That includes another team member's personal
  rules that an older memory still files among people and companies.
- Reading costs nothing, asks no model, contacts no one and changes
  nothing.
- Each portion stays small enough to transfer comfortably, and a memory of
  any size can be read to the end.
- Memory can change while it is being read. The reading must say so, so the
  operator knows whether to read again.

## Acceptance

- In tests built on memories of known content, a full reading returns
  exactly the records about people and companies planted there: each once,
  none missing, nothing else.
- On the MrCall support engine in service, a full reading returns each
  record once. The records it returns, together with those it held back as
  working rules, match a count of the same part of memory taken
  independently of the reading, at the same moment.
- When memory changes during a reading, the reading says so. Records that
  stayed unchanged throughout still appear exactly once.
- No record from another company and no working rule ever appears. Tests
  prove it by planting another company's records and another team member's
  personal rule, including one filed among people and companies.
- A full reading makes no paid request and leaves memory unchanged.
- Before reading, the operator can tell from what an engine declares about
  itself whether it offers this reading. An engine that predates it is
  recognised as lacking it, not mistaken for an empty memory.
- The MrCall support engine in service offers this reading to the operator
  session in the MrCall workspace.

## Assumptions

- Most records state whether they describe a person or a company. The few
  that state another kind or none are shown and counted, not hidden.
- Listing what the profile owner can already search and read grants access,
  not authority: nothing it returns can change memory or reach anyone.
