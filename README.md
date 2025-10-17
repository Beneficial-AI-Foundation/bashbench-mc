# Model checking and BashBench

initial prompt:

> ok there's a couple restricted contexts where i think we could make progress integrating model checking with a standard compiletime effect system (or even just monads) 

> the restricted contexts are interacting with postgres (to do IO) and a finite list of bash commands (to do sysadmin tasks, like in BashBench (Bhatt et al, i can't remember if 2024 or 2025). 

> In the sysadmin case: I'm thinking like the atoms of LTL describe the OS state-- which users have which perms in the system, network config, etc. so the LTL specs capture the "effect on the world" (where our world is restricted enough that we can do this). then, if pure functions are _choosing_ actions (bash commands) to take (execute), we can do FV over the pure functions but model checking over the impure stuff. could you riff on this, make the case this might be a thing, go over any problems or difficulties i'd face? 
