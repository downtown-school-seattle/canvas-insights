# Admins: account changes, new students from Ravenna, and data retention

**Account changes** and **Data retention** are in the **Admin** menu, for
Insights admins. **New students from Ravenna** is in the **Records** menu,
for Insights admins and the people named for it.

All three are also on one page, **Admin → Admin tools**, which Canvas's
left-hand menu opens directly: its **Admin tools** item (a sliders icon)
shows only for people with a Canvas account admin role, and opens only for
Insights admins and the Ravenna list. Each tool there says where it stands
since its last check, so you can see at a glance whether anything is
waiting. To let someone in, add them in **Settings → Who handles what**;
taking them off works on their next click. The item appears once a Canvas
admin opens the LTI developer key and saves it again.

## Account changes

1. Open **Setup** at the bottom. Switch on **Google Workspace accounts**,
   name the Workspace admin to act as and the domain, and check the email
   patterns, units and groups. List shared and service accounts under
   **Never touch**. **Setting up Google** has the scopes to add.
2. Choose **Check now**. The first check only notes who's in the school's
   records; from then on, people who join or leave show up.
3. **Changes** lists what each account needs: **Ready**, **Waiting** (a
   leaver's grace days), **Held** or **Done**. Tick the ready ones and
   **Make changes**. A new account's first password shows once; copy it if
   you're handing it out.
4. **Write email to Blackbaud** uses your own Blackbaud sign-in: choose
   **Sign in to Blackbaud** when asked. If Blackbaud doesn't keep the email,
   download **Blackbaud emails** under **Lists for other systems** and
   import it in Blackbaud.
5. Under **Lists for other systems**, download the door-access and sign-in
   lists, import them there, then **Mark done**.
6. **End dates and holds:** give a temporary staff member an end date, hold
   someone's account open past it, or mark someone who left before Insights
   started checking as already left.
7. To have changes made each night, tick them under **Done automatically by
   the accounts job** (once the job is set up; see SETUP.md). You'll get a
   notice when it makes changes or something waits for you.

## New students from Ravenna

1. An Insights admin pastes a Ravenna API key in **Setup** (Ravenna → Setup →
   API tokens), and checks the ID pattern, the year they enroll for and the
   other words Blackbaud's columns need.
2. **Check now** lists the students Ravenna says are enrolling: **Not in
   Blackbaud yet**, **In Blackbaud**, **Same name in Blackbaud, other ID**
   (look before importing) and **Was coming, isn't now**.
3. Under **Blackbaud import files**, **Download all six** and import them in
   Blackbaud (Core → Import) in order: candidates and parents, then
   relationships, roles, decisions and sending schools. Choose **Everyone
   enrolling** to remake them for everyone.

## Data retention

1. Read **The policy**. **Change the rules** to set each rule's days or turn
   it off, then **Adopt this policy**. The starting numbers aren't legal
   advice: check them against your state's rules.
2. **Check now** shows each part as **To do**, **To look at** or **In line**.
3. For former accounts past the rule: tick them, **Hand on files** to the
   person taking over their work, then type the number of accounts and
   **Delete**. (Tick **None of their files need handing on** if that's so.)
4. For unused accounts: tick the ones that aren't needed and **Suspend**.
5. Under **Each year, by hand**, choose **Reviewed today** after each review.
