## PLC diff

Read: PLCopen XML (CODESYS V3.5 SP19) · 0 files skipped as unrecognised

**5 changes**

### Check first

- ⚠ content plc-diff can't model yet: **changed** `project.xml:dataTypes[MotorState]`
  ```diff
  @@ -5,4 +5,5 @@
           <value name="Stopped"/>
           <value name="Running"/>
  +        <value name="Faulted"/>
         </values>
       </enum>
  ```

### Blocks

- **changed** `Conveyor/localVars.Speed` initial: `100` → `80`
- **added** `Conveyor/outputVars.Fault`: `BOOL`
- **changed** `Conveyor/network 1`
  ```diff
  @@ -1,4 +1,4 @@
   IF Start AND NOT Stop THEN
  -    Running := TRUE;
  +    Running := Speed > 0;
   ELSIF Stop THEN
       Running := FALSE;
  ```

### Global tags

- **changed** `Config0/Res0.StopButton` address: `%IX0.1` → `%IX0.2`
