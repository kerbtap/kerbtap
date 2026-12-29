# Guidelines template

Copy this file to `docs/guidelines/<topic>.md` and replace the example text. kerbtap reads every `.md` file in
this folder except this one. The format follows the structure and the verbal forms of ISO/IEC Directives, Part 2
(ninth edition, 2021). That document is the authority; this file copies none of its text.

How the format works:

- A document has the clauses `## 1 Scope`, `## 2 Normative references` and `## 3 Terms and definitions`, in this
  sequence. Each later clause is `## N <group>`, with N from 4.
- Each rule is a numbered subclause, `### N.M <title>`, with one verbal form: `shall` (a requirement), `should`
  (a recommendation) or `may` (a permission). Write `shall`, not `must`.
- A rule uses one verbal form only. It can use that form more than one time.
- A paragraph that starts with `NOTE` or `EXAMPLE`, text in backticks and code blocks are not part of the rule
  statement. The verbal form check ignores them, so write the verbal form of a rule as a plain word.
- A broken `shall` rule blocks a change in the code review. A broken `should` rule is reported and does not block.
  A `may` rule gives no finding.

Check the format with `kerbtap review-brief guidelines`.

## 1 Scope

This document gives the naming rules and the error handling rules for the code of this project. Replace this
sentence with what the document covers, and with what it leaves out.

## 2 Normative references

The documents below are required to apply this document. List each one with its identifier. If there is none,
write "There are no normative references."

- ISO/IEC Directives, Part 2: Principles and rules for the structure and drafting of ISO and IEC documents

## 3 Terms and definitions

For this document, the terms and definitions below apply.

### 3.1 public function

A function that code outside its module can call.

## 4 Naming

### 4.1 Names of public functions

A public function shall have a name that starts with a verb.

EXAMPLE `load_config` is correct. `config` is not correct.

### 4.2 Length of names

A name should be 40 characters or less.

NOTE A longer name is allowed when a shorter one hides the meaning. The reviewer reports it and does not block.

## 5 Error handling

### 5.1 Messages

An error message shall name the value that caused the error.

### 5.2 Retry

A function that calls a network service may retry the call.
