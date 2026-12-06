---
title: See how an electric motor will perform before you build it
---

# FluxPathSim

**See how an electric motor will perform before you build it.**

Electric cars, e-bikes, drones and many machines are driven by motors with permanent magnets inside them.
FluxPathSim lets you describe such a motor with about 30 measurements and choices: how big it is, where its magnets
sit, how its copper wire is wound. Within seconds it tells you how hard the motor can turn (its torque), how much
power it delivers at every speed, and how much of the electricity it turns into motion rather than heat.

It gets there by treating the motor's magnetism like water flowing through a network of pipes: the steel parts are
wide pipes, the air gaps are narrow ones, and the magnets and copper coils are the pumps. That network is quick to
solve, so a whole motor takes seconds instead of the hours a detailed computer simulation needs. Yet on every motor
checked so far, its torque and power agree with those detailed simulations to within about 10 % (a little more at the
highest speeds). That makes it a quick way to try many ideas and see what each change does, before a final design is
checked in detail.

It is written for motor engineers, and just as much for students and anyone curious about how these motors work:
change a dimension and watch what happens.

[Download](download.md){ .md-button .md-button--primary }
[Read the user guide](guide/index.md){ .md-button }
[Support the project](support.md){ .md-button }

**Latest version: 1.1.1** (30 November 2026). Free and open source under the Apache License 2.0. A ready-to-run
program for Windows, or install it with Python on Windows, macOS or Linux (`pip install "fluxpathsim[gui]"`).

![Cross-section of the 2004 Prius motor, drawn by FluxPathSim: steel in grey, copper wire in orange, magnets in red and blue](img/home-prius-motor.png){ width="520" }

A slice through the motor. The outer ring is fixed; the inner part, with the magnets, turns.

## An example: the 2004 Toyota Prius motor

The motor from the 2004 Prius hybrid has been measured and published in detail, so it comes built in as an
example. FluxPathSim works it out in 10 to 30 seconds, depending on the computer:

| Result | FluxPathSim | For comparison |
|---|---|---|
| Most torque (turning force) | about 385 N m, up to 1,279 rpm | 400 N m, published by Toyota |
| Most power, on a 500-volt supply | 51.5 kW (69 horsepower) at 1,344 rpm | |
| Best efficiency | 96.3 % of the electrical power becomes motion | |
| Strength of the magnets, as the copper windings feel it | within 1.5 % of a detailed simulation | detailed computer simulation (FEMM) |

![The most torque and power the Prius motor can give at each speed](img/home-prius-torque-power.png)

![How efficient the Prius motor is at every speed and torque it can reach](img/home-prius-efficiency.png)

The darker the green, the less energy is lost as heat.

## What it covers

- **Many motor layouts:** magnets buried in the rotor in a straight line, a V or two Vs, or glued to its surface;
  windings of round wire, or of flat copper bars ("hairpins") as in many recent electric cars.
- **Results:** torque and power at every speed, where the energy is lost, efficiency maps, warnings when part of a
  design is pushed too hard, and the weight of the steel, copper and magnets.
- **Tools:** a helper for laying out the winding, side-by-side comparison of up to four designs, automatic "what if"
  runs over any dimension, and export to CAD and to detailed simulation software.

The [Features](features.md) and [Accuracy](accuracy.md) pages give the details in engineering terms, and
[Limitations](limitations.md) says plainly what FluxPathSim does not do.
