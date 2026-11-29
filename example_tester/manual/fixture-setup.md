# Fixture set-up

The Smart Sensor Board is tested in the bed-of-nails fixture connected to the power supply, the multimeter and the test PC (USB-serial adapter).

![The Smart Sensor Board](../assets/example.png)

1. Switch on the power supply and the multimeter **before** starting the tester.
2. Open the fixture lid and place the board with the antenna towards the hinge.
3. Close the lid until it latches. The green *READY* lamp lights up.
4. Run the test program. Do not open the lid while a test is running.
5. After the run, open the lid and put the board in the PASS or FAIL tray according to the result.

> Wear an ESD wrist strap connected to the bench ground whenever you handle boards.

## Daily check

At the start of each shift, run the **Quick Sanity** program on the golden sample (serial number *GOLDEN-01*). It must pass; otherwise do not test production units and call your supervisor.
