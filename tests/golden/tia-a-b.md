## PLC diff

Read: TIA Openness XML (TIA Portal V20) · 0 files skipped as unrecognised

**7 changes**

### Check first

- ⚠ safety program: **changed** `PLC_1/Program blocks/Safety/Main_Safety_RTG1/network 1`
  ```diff
  @@ -1,5 +1,5 @@
   "ESTOP1_DB":ESTOP1{V1.6}(
       ACK := "Ack",
  -    ACK_NEC := true,
  +    ACK_NEC := false,
       E_STOP := "EStop_CH1",
       TIME_DEL := T#0ms,
  ```

### Blocks

- **added** `PLC_1/PLC data types/UDT_Drive/Reverse` (and the same in 2 places that use it): `Bool`, initial `false`
- **changed** `PLC_1/Program blocks/DB_Line/Static.Lengths` elements
  ```diff
  @@ -1,2 +1,2 @@
   [0] = 1.5
  -[1] = 2.0
  +[1] = 2.5
  ```
- **changed** `PLC_1/Program blocks/FB_Conveyor/network 1`
  ```diff
  @@ -1 +1 @@
  -#Running := (#Start OR #Running) AND NOT #Stop
  +#Running := (#Start OR #Running) AND NOT #Stop AND #Guard
  ```
- **added** `PLC_1/Program blocks/FB_Conveyor/network 2`
  ```diff
  +Title: Limit the setpoint
  +// Belt is rated for 2.5 m/s
  +Move{no ENO}(en := (#Drive.Speed > 2.5{Real} {Real}), in := 2.5{Real}, out1 => #Drive.Speed)
  ```
- **changed** `PLC_1/Program blocks/Tools/FC_Average/network 1`
  ```diff
  @@ -1,5 +1,5 @@
   //Average of the last two readings
   #Result := (#A + #B) / 2;
  -IF #Result > 100 THEN
  -    #Result := 100;
  +IF #Result > 50 THEN
  +    #Result := 50;
   END_IF;
  ```

### Global tags

- **changed** `PLC_1/PLC tags/IO.Guard_OK` address: `%I0.2` → `%I0.3`
