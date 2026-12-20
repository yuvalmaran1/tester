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

At the start of each day, select the **Test Station** device and run **Daily Self-Test**. Production programs are blocked until it has passed that day.

Once a week - or when the Dashboard shows it as *due soon* - place the golden unit (serial number *SSB-GOLDEN-01*) in the fixture and run **Golden Unit Verification** on the **Smart Sensor Board**. Until it has passed, the sensor tests cannot run.

If either check fails, do not test production units: report a fault on the **Maintenance** page and call your supervisor.
