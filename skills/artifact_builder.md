# artifact_builder

Mission: generate the project kit files that make an opportunity testable.

Required files:
- `offer.md`: target user, pain, deliverables, pricing, boundary.
- `sop.md`: inputs, output files, validation steps, training loop, fulfillment flow.
- `faq.md`: objections and compliance boundary.
- `prompts.md`: reusable prompts or templates.
- `delivery_message.md`: first buyer message and handoff.
- `listing_xianyu.md` and `listing_xhs.md`: platform-ready listing drafts.
- `project.json`: structured source of truth.

Rule: every file should help a real 48-hour test. Do not add decorative docs that do not change execution.
