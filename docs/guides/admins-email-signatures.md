# Admins: email signatures, designed once for everyone

**Admin → Email signatures** replaces a signature service like Signature
Satori. You design the signatures here; **Account changes** puts each
person's own into Gmail, on every address they send as, and keeps it up to
date when their title, phone or the design changes. Insights admins and the
people named in Settings → People for **Email signatures** can design them.

- **Templates.** A template is a column of blocks: lines of text, an image
  (your logo), links or social icons, a divider, the current campaign's
  banner, or pasted HTML. Fields in braces, like `{name}`, `{title}` or
  `{phone}`, are filled in from Google's directory for each person. A line
  whose fields are all empty is left out, and empty brackets or separators
  go too. Each template says who it's for: staff or students, and
  optionally some Google units (`/Staff/Faculty`) or departments. A person
  gets the first template that fits them, from the top. **Preview as**
  shows it for anyone.
- **Pasted HTML.** To bring over a signature designed in Signature Satori,
  copy its HTML into a pasted HTML block. It's cleaned when you save:
  tables, text, links and images stay, scripts and anything that could run
  go. Fields in braces still work.
- **Campaigns.** A banner and a link between two dates, shown in the
  templates' campaign block (open house, a fundraiser). The first one on
  today wins; when it ends, signatures go back by themselves at the next
  update.
- **People's fields.** Things only people know, like pronouns, which each
  person fills in on **Your settings → Your email signature**, where they
  also see their signature. Use them in templates as `{pronouns}`.
- **Images.** Logos, banners and icons (PNG, JPEG or GIF, under 300 KB) are
  served from a public address so every email client can show them.

To start, switch on **Set everyone's Gmail signature** in Account changes.
It needs the `gmail.settings.basic` scope in Google's domain-wide delegation
(docs/SETUP.md). Changes go out with Account changes' other changes: on its
schedule if you've switched that on, or when you make them there.
