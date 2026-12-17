# Brief: let the operator read who is in company memory

Date: 2026-12-17 · Owner repo: `mrcall-desktop` · Status: draft

## Intent

The owner wants to write to everyone who had a good relationship with
MrCall: customers, former customers, friends who used it for free, and
suppliers such as the accountant. Choosing that audience means reading what
the company memory knows about each person and company.

On 16 December the MrCall company memory held 2,394 records. About 1,500
of them describe people and companies. The rest are company facts, such as
prices and opening hours, and the personal working rules of each team
member.

Today the operator working outside Desktop can learn only how many records
memory holds. It can ask the engine's assistant about someone it can
already name, one paid question at a time. It cannot find out who is in
memory. Without that, the audience has to be rebuilt from mailboxes and the
CRM, losing what memory already knows.

## Scope

- The operator can read, one portion at a time, every record about a person
  or a company in the memory of the company its profile belongs to, in
  full.
- The operator can ask for people only, companies only, or every such
  record. Records that do not state whether they describe a person or a
  company appear in the full reading, marked as such.
- Each reading reports how many records there are of each kind, so the
  operator knows when it has read everything.
- The operator can tell before reading whether a given engine offers this.

## Out of scope

- Changing, merging or deleting anything in memory.
- Company facts and working rules.
- Deciding who had a good relationship with MrCall. That judgement belongs
  to whoever uses the list.
- The message, its recipients and the sending: the outreach itself.
- Offering this reading to AI assistants connected through Desktop's remote
  connection.
- Engines that have not been updated: they keep working as they do today.

## Constraints

- The operator sees exactly what the profile owner may already see, and
  nothing more. Nothing from another company's memory, and no other team
  member's personal working rules.
- Reading costs nothing, asks no model, contacts no one and changes
  nothing.
- Each portion stays small enough to transfer comfortably, and a memory of
  any size can be read to the end.
- Memory can change while it is being read. The reading must say so, so the
  operator knows whether to read again.

## Acceptance

- Reading the MrCall memory from start to finish returns every person and
  company record exactly once. The number of records read matches the
  counts the reading itself reports.
- When memory changes during a reading, the reading says so. Records that
  stayed unchanged throughout still appear exactly once.
- No record from another company and no other team member's working rule
  ever appears, including in tests built to tempt exactly that.
- A full reading makes no paid request and leaves memory unchanged.
- Before reading, the operator can tell from what an engine declares about
  itself whether it offers this reading. An engine that predates it is
  recognised as lacking it, not mistaken for an empty memory.
- The MrCall support engine in service offers this reading to the operator
  session in the MrCall workspace, and a full reading of its memory meets
  every criterion above.

## Assumptions

- Most records state whether they describe a person or a company. The
  reading counts those that do not instead of hiding them.
- Listing what the profile owner can already search and read grants access,
  not authority: nothing it returns can change memory or reach anyone.
