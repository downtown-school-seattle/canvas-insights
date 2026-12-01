# School profiles (for forks)

A school running its own fork can keep its choices here, in a file named
after its Canvas address (`example.instructure.com.toml`, in the format of
`school.example.toml`). Insights reads it when it's connected to that Canvas.

Most schools don't need this: put the same TOML in the deployment as
`SCHOOL_PROFILE` (see docs/SETUP.md), so nothing about your school is in the
shared code.
