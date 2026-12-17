# Brief: let the operator read who is in company memory

Date: 2026-12-17 · Owner repo: `mrcall-desktop` · Status: draft

## Intent

The company memory holds about 2,400 records on the people and companies
MrCall has dealt with. Today an operator outside Desktop can only learn how
many there are, not who they are or what memory says about them.

The owner wants to write to everyone who had a good relationship with
MrCall: customers, former customers, friends who used it for free,
suppliers such as the accountant. Choosing that audience means reading what
memory knows about each person and company. Without that, the audience has
to be rebuilt from scratch out of mailboxes and the CRM, losing what memory
already knows.

## Scope

- An authorized operator can go through the whole company memory, one
  portion at a time, and read each record about a person or a company.
- The operator can ask for people only, companies only, or both, and can
  see how many records there are of each kind.
- The operator can tell in advance whether a given engine offers this.

## Out of scope

- Changing, merging or deleting anything in memory.
- Deciding who had a good relationship with MrCall. That judgement belongs
  to whoever uses the list.
- The outreach campaign itself.

## Constraints

- The operator sees exactly what the profile owner may already see, and
  nothing from another company's memory.
- Reading memory costs nothing and contacts no one.
- A large memory can be read in full without overloading the connection.

## Acceptance

- Going through the MrCall memory from start to finish returns every record
  exactly once, and the total matches the count the engine reports.
- No record from another company ever appears.
- An engine without this capability says so, rather than failing.

## Assumptions

- Records already state whether they describe a person or a company.
- Letting the owner read their own memory widens access, not authority.
