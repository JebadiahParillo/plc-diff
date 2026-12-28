## PLC diff

Read: PLCopen XML (CODESYS V3.5 SP19) · 0 files skipped as unrecognised

**5 changes**

### Blocks

- **changed** `FB_Pump` declaration
  ```diff
  @@ -1,4 +1,4 @@
   VAR_INPUT
       xStart : BOOL; // green button
  -    xStop : BOOL;
  +    xStop : BOOL; // red button, normally closed
   END_VAR
  ```
- **added** `FB_Pump/network 2`
  ```diff
  +Title: Dry run
  +xFault S= P(xLevelLow)
  ```
- **changed** `FB_Pump/network 3`
  ```diff
  @@ -1,2 +1,2 @@
  -tonRun:TON(IN := xPump, PT := T#5S, ET => tElapsed)
  +tonRun:TON(IN := xPump, PT := T#8S, ET => tElapsed)
   xProven := tonRun.Q
  ```
- **changed** `FB_Pump/ACT_Reset/network 1`
  ```diff
  @@ -1 +1 @@
  -xFault := FALSE;
  +xFault := xStop;
  ```

### Global tags

- **changed** `GVL_IO.rMax` initial: `4.0` → `4.5`
