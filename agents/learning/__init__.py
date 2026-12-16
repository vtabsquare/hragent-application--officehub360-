"""Learning from corrections (06_LEARNING_FROM_CORRECTIONS_PLAN.md).

Detect -> Help -> Observe -> Verify -> Record -> Learn -> Apply, written once:

  adapters/    what each module declares (issue type, features, fix types, window)
  assists.py   the Assist Catalog: authored help, never invented by an AI model
  experience.py the shared loop: WATCHING, re-run verification, fix-type
               detection, one experience row per case, personal hints
  learners.py  readable statistics over many experiences -> playbook proposals
  playbook.py  approved recommendations, scope order, versioning, rollback

Nothing here writes to the app's data. A person always makes the change, and a
named L3 approves any change to how the agents behave for everyone.
"""
