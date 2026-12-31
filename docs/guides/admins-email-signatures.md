# Admins: email signatures, designed once for everyone

**Admin → Email signatures** replaces a signature service like Signature
Satori. You design the signatures here; **Account changes** puts each
person's own into Gmail, on every address they send as, and keeps it up to
date when their title, phone or the design changes. Insights admins and the
people named in Settings → People for **Email signatures** can design them.

- **Templates.** A template is made of blocks: lines of text, an image
  (your logo), each person's photo, links or social icons, a divider, a
  space, the current campaign's banner, or pasted HTML. Under **Layout**,
  blocks go one under another or **side by side**, with each block in the
  left or right column (**To the left**, **To the right**) and an optional
  line between them; the link colour is set there too. A line of text can
  have a bold label before it (`Email:`), a link (`mailto:{email}`,
  `tel:{phone}` or a web address) and its own colour. Fields in braces, like `{name}`, `{title}` or
  `{phone}`, are filled in from Google's directory for each person. A line
  whose fields are all empty is left out, and empty brackets or separators
  go too. Each template says who it's for: staff or students, and
  optionally some Google units (`/Staff/Faculty`) or departments. A person
  gets the first template that fits them, from the top. **Preview as**
  shows it for anyone.
- **Photos.** A photo block shows each person's own headshot, round or
  square. People add theirs on **Your settings → Your email signature**;
  under **People's fields**, **Someone's photo** sets one for anyone (to
  bring over the photos from your old signatures). Photos are cropped to
  the middle in the browser and kept as a round PNG with clear corners, so
  they're round in every email client. People without a photo simply have
  none in their signature.
- **Pasted HTML.** To bring over a signature designed in Signature Satori,
  copy its HTML into a pasted HTML block. Use `{photo}` (or
  `{photo_square}`) where its image address was for the person's photo. It's cleaned when you save:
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
