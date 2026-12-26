// Step-by-step guides for students, the first time they do each thing: plan next year, ask for something,
// and their part of a work recovery or academic support plan. Short, pointing at the real buttons, and ending
// on what happens next. Each starts once by itself; × or "Don't start guides by themselves" stops it.

import type { Guide } from "./guides";

export const ABSENCE_GUIDE: Guide = { id: "student-absence", title: "Plan an absence", auto: true, steps: [
  { title: "Your dates", text: "Your first and last day away. Plan as soon as you know, at least a week ahead.", target: "First day away" },
  { title: "Work while you're away", text: "Insights lists the work due in each class while you're out and just after you're back. Untick any class you won't miss, and say when you'll do each piece.", target: "Work while you're away" },
  { title: "Send it", text: "Choose a reason (and add a note if you like), then Send to my teachers.", target: "Send to my teachers" },
  { title: "What happens next", text: "Each teacher approves their own class, or asks you to change the plan. You'll see their answers under My requests, and they may give you new due dates in Canvas. If your plans change, open it there and cancel it." },
] };

export const BOOKING_GUIDE: Guide = { id: "student-booking", title: "Book test accommodations", auto: true, steps: [
  { title: "The class and the test", text: "Choose the class, then the test from the list. If it isn't there, choose Something else and type its name.", target: "Class" },
  { title: "Your accommodations", text: "The ones you'll use for this test. If your school keeps yours on file they're already ticked: untick any you don't need. Read any note that shows up, like handing in a tool a day ahead.", target: ".rq-fieldset" },
  { title: "When", text: "The date and a start time. If none of the times work, say what would, and your teacher will choose a time with you.", target: "Date" },
  { title: "Book it", text: "Book (or Send to my teacher) sends it. Your teacher hears about it, and it's under My requests, where you can cancel it.", target: /^(Book|Send to my teacher)/ },
] };

export const CHANGE_GUIDE: Guide = { id: "student-change", title: "Ask for a schedule change", auto: true, steps: [
  { title: "Drop, add, or both", text: "Tick any classes to drop, and add courses from the school's list (start typing), or type one that isn't listed.", target: ".rq-fieldset" },
  { title: "Say why", text: "A sentence on why helps the people who approve it.", target: "Why?" },
  { title: "Send it", text: "Send the request when it's ready.", target: "Send the request" },
  { title: "What happens next", text: "The teachers of any class you'd drop, and your advisor, approve it; you hear as each one does. Then the registrar makes the change. Keep going to your current classes until you hear it's done." },
] };

export const PLAN_GUIDE = (year: string): Guide => ({ id: "student-plan", title: `Plan ${year}`, auto: true, steps: [
  { title: "Your four years", text: "Your courses so far come from Canvas, year by year. The years ahead are yours to plan, with your advisor.", target: "Four years" },
  { title: `Plan ${year}`, text: `Choose Plan ${year} to plan next year one subject at a time.`, target: /^Plan \d{4}/, done: () => !!document.querySelector(".flow") },
  { title: "Choose your courses", text: `In Plan ${year}, each row is a subject: what you've taken, then the courses that usually come next (highlighted). Click a course, or drag it into next year's list. × takes one off.`, target: ".flow" },
  { title: "Check your requirements", text: "Graduation requirements shows what you've earned, what's planned, and what's still needed.", target: "Graduation requirements" },
  { title: "Send it to your advisor", text: "When next year looks right, Send to my advisor. They approve it or ask for changes with a note, and you hear either way. You can still change it until course requests close.", target: "Send to my advisor" },
] });

export const RECOVERY_GUIDE: Guide = { id: "student-recovery", title: "Your work recovery plan", auto: true, steps: [
  { title: "What to turn in", text: "Each teacher has sorted the work you missed. To do is what you need to turn in, soonest first, with the date for each. Modified means it's been changed for you: read the note.", target: "To do" },
  { title: "Tick it off", text: "Tick each one when you've turned it in. Your teachers and the coordinator see how you're doing.", target: ".rc-todo input" },
  { title: "Excused work and notes", text: "Excused work won't count against you, but it's worth a look. Notes from your teachers are at the bottom.", target: /don't need to turn in$|^From your teachers/ },
] };

export const EAP_GUIDE: Guide = { id: "student-eap", title: "Your academic support plan", auto: true, steps: [
  { title: "Your steps", text: "What you've agreed to do. Tick each one off when it's done; your advisor and the team see it.", target: ".asked" },
  { title: "Your times", text: "Check-ins, office hours or tutoring to come to. They're in your Canvas Calendar too.", target: "Your times" },
  { title: "Your whole plan", text: "Below is the whole plan: why it started, everyone's steps, and where to get help. Your advisor goes through it with you, and you'll check in on the dates shown.", target: "Your whole plan" },
] };
