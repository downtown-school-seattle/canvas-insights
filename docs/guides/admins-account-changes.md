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
   - **Staff in JumpCloud:** switch on **Staff accounts start in JumpCloud**,
     paste a JumpCloud service account's API key (JumpCloud → Settings →
     Service Accounts, with a role that can create and suspend users), and
     name the group that's bound to your Google Workspace directory. New
     staff are made in JumpCloud, which makes their Google account; leavers
     are suspended in JumpCloud, which suspends Google too. The setup check
     tests the key.
   - **New students before their first day:** from **Count new students
     from** (08-01, August 1, unless you change it), next year's new
     students count as joining while they're still candidates in Blackbaud:
     they get their Google account, unit and class-year groups, and appear on
     the door and sign-in lists. **Who counts:** by default, the students
     Ravenna says are coming, once New students from Ravenna finds them in
     Blackbaud (as candidates, by their Blackbaud ID); or, without Ravenna,
     candidates with **Blackbaud's status for enrolled**. A family's email in
     Blackbaud is never used as theirs: they get one from the email pattern.
     A new Google account carries the student's Blackbaud ID as its Employee
     ID. Anyone who stops counting (withdrawn in Ravenna, say) is treated like
     anyone who leaves, after the grace days. Leave the date empty to wait
     until Blackbaud makes them students. Reading admissions needs an
     admissions role on Insights' Blackbaud account; the check says so if it
     can't.
   - **Graduates:** name a **Graduates' unit** (/Alumni, say) under People
     who leave: a student who leaves in their class year moves there after
     the grace days instead of being suspended, and is suspended after
     **Keep graduates' accounts for** (0 keeps them as alumni accounts).
   - **The rest of an account manager** (in place of Patronum or similar),
     each switched on in Setup and listed with the other changes:
     - **Signatures:** a template for staff (and one for students, if you
       want), one line each, with {name}, {title}, {school}, {phone} and the
       like. Title, department and phone come from Google's directory; a line
       whose details are all empty is left out. A signature is set only when
       it differs from the template's.
     - **School calendars:** calendar IDs added to every staff member's (or
       student's) calendar list.
     - **Class shared drives:** one for each class in Blackbaud this year,
       named from a pattern, with its teachers managing it and its students
       in the role you choose. Members are added, never taken off.
     - **Leavers' Drive files:** after their grace days, a leaver's Drive
       files go to the account you name (an archive account, say).
     - **Door access in UniFi Access:** each person (staff, students, or
       both) gets a door access user with the access policies you name;
       leavers' are turned off after the grace days, and turned on again if
       they return. Insights runs outside the school, so UniFi Access needs an
       address it can reach: a Cloudflare Tunnel to the console's port 12445.
       With this on, the door-access list isn't needed.
     **Setting up Google** lists the extra delegation permissions these need,
     and the setup check says if Google refuses one.
2. Choose **Check now**. The first check only notes who's in the school's
   records; from then on, people who join or leave show up.
3. **Changes** lists what each account needs: **Ready**, **Waiting** (a
   leaver's grace days), **Held** or **Done**. Tick the ready ones, then
   **Next: Check, then make them** shows each kind of change and how many.
   **Make N changes** does them. A new account's first password shows once;
   copy it if you're handing it out.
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
   - **Student's Blackbaud ID → Generated (292103):** each new student gets
     an ID at the check: the class year's last two digits, the year of school
     they start in (9th grade is 1, 10th is 2...), then the next number from
     101 after the highest Blackbaud already has for those three digits
     (alphabetically by last name within one check). 292103 is the class of
     2029, started as a sophomore, third. It goes in both the host ID and the
     student ID, and Insights keeps it: it never changes. Parents follow it
     with 1, 2... (2921031). A student with no grade in Ravenna gets no ID
     and stays out of the files until they have one. Students imported
     before, under Ravenna's student ID, keep that.
2. **Check now** lists the students Ravenna says are enrolling: **Not in
   Blackbaud yet**, **In Blackbaud**, **Same name in Blackbaud, other ID**
   (look before importing) and **Was coming, isn't now**.
3. Under **Blackbaud import files**, choose who goes in them (**Not in
   Blackbaud yet**, or **Everyone enrolling** to remake them for everyone),
   then **Next: Download and import, in order**. The files are numbered in
   the order Blackbaud needs them: candidates, parents, relationships
   (student and parent), spouses (two parents in one household), candidate
   roles, decisions, sending schools. Download each, or **Download them
   all**, and import them in Blackbaud (Core → Import) in that order. Spouses
   has the same columns as Relationships, so the same import template works;
   leave **Spouses' relationship** empty in Setup if you don't want them.
   A parent already in Blackbaud (a brother's or sister's, with one of the
   roles under **Parents' roles in Blackbaud**, and the same email and first
   or last name) isn't added again: the new student's relationship uses the
   ID they have, and spouses who are both there already are left alone. A
   parent new to two brothers or sisters in the same files is added once.
   - **Adding them directly** (optional, off unless an Insights admin turns
     it on in Setup → Adding them to Blackbaud): **Add to Blackbaud directly**
     previews the new students, the parents new to Blackbaud and the
     relationships, then adds them as you, with your own Blackbaud sign-in
     (**Sign in to Blackbaud** if it asks): each student with their
     Blackbaud ID, their candidate record (year, grade, checklist), each new
     parent, and the student, parent and spouse relationships. Anything
     already made is never made again. Candidate roles, decisions, sending
     schools and parents' addresses and phones still come from the files.
4. **Joining checklists** (if you also handle Arrivals & exits): tick the
   students, then **Next: Their first day, then start**, give the first day
   and **Start N checklists**. Each opens in Arrivals & exits, with a step to
   ask their last school for records. If Ravenna later stops listing someone,
   their checklist lists what to undo.
   - **Joining, step by step** shows each coming student in one row: their
     Blackbaud ID, Blackbaud, Google, Canvas, classes, advisor and checklist,
     each ticking itself as the page that does it finishes. A student's name
     opens their checklist.
   - **Canvas accounts** (Insights admins): once a student's Google account
     is there, **Make N Canvas accounts** makes them in Canvas as you (login
     their school email, SIS ID their Blackbaud ID, the login method
     Courses & rosters uses), after a confirm. **Check Canvas** first finds
     any Canvas already has, so none is made twice. Their checklist is then
     linked to the Canvas account.
5. Looking ahead (4-year planner) counts these students in their own grades
   for next year, unless someone types a number there.

## Data retention

1. Read **The policy**. **Change the rules** to set each rule's days or turn
   it off, then **Adopt this policy**. The starting numbers aren't legal
   advice: check them against your state's rules.
2. **Check now** shows each part as **To do**, **To look at** or **In line**.
3. For former accounts past the rule, three steps: tick them; **Hand on
   files** to the person taking over their work (or tick **None of their
   files need handing on**); then check the summary, type the number of
   accounts and **Delete**. Google can restore a deleted account for 20 days.
4. For unused accounts: tick the ones that aren't needed and **Suspend**.
5. Under **Each year, by hand**, choose **Reviewed today** after each review.
