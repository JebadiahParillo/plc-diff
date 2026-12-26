## PLC diff

Read: Rockwell L5X (Logix Designer 35.01) · 0 files skipped as unrecognised

**15 changes**

### Check first

- ⚠ controller firmware: **changed** `Conveyor_Cell` firmware: `35.11` → `35.13`
- ⚠ safety program: **changed** `Conveyor_Cell` safety_signature: `1A2B3C4D - 12/04/2026, 03:20:11.482 PM` → `5E6F7081 - 12/11/2026, 04:02:55.120 PM`
- ⚠ safety program: **changed** `SafetyProgram/SafetyMain/network 0`
  ```diff
  @@ -1 +1 @@
  -DCS(EStop_DCS,EMERGENCY STOP,EQUIVALENT - ACTIVE HIGH,500,MANUAL,MANUAL,DI:I.Pt00Data,DI:I.Pt01Data,DI:I.InputStatus,S_Reset) OTE(S_EStop_OK);
  +DCS(EStop_DCS,EMERGENCY STOP,EQUIVALENT - ACTIVE HIGH,1000,MANUAL,MANUAL,DI:I.Pt00Data,DI:I.Pt01Data,DI:I.InputStatus,S_Reset) OTE(S_EStop_OK);
  ```
- ⚠ safety program: **changed** `Tasks/SafetyTask` Rate: `20` → `10`
- ⚠ safety program: **changed** `Tasks/SafetyTask` Watchdog: `20` → `10`

### Blocks

- **added** `UDT_Belt/Running`: `BOOL`
- **changed** `Add-On Instructions/Belt_Ctrl/Input.JamTime` initial: `3000` → `2000`
- **changed** `I/O/Belt_VFD/network 1`
  ```diff
  @@ -1,3 +1,3 @@
   <Ports>
  -  <Port Address="192.0.2.21" Id="2" Type="Ethernet" Upstream="true"/>
  +  <Port Address="192.0.2.22" Id="2" Type="Ethernet" Upstream="true"/>
   </Ports>
  ```
- **changed** `MainProgram/Filter/network 1`
  ```diff
  @@ -1,2 +1,2 @@
  -LPF_01:LPF(In := Belt1.Speed, Initialize := BNOT__F(In := Conv_Run))
  -Speed_Filtered := LPF_01.Out
  +LPF_02:LPF(In := Belt1.Speed, Initialize := BNOT__F(In := Conv_Run))
  +Speed_Filtered := LPF_02.Out
  ```
- **changed** `MainProgram/Main/network 0`
  ```diff
  @@ -2,4 +2,5 @@
   [ XIC(Conv_Start)
   , XIC(Conv_Run)
  +, XIC(Jog)
   ]
   XIC(Conv_Stop) OTE(Conv_Run);
  ```
- **added** `MainProgram/Main/network 1`
  ```diff
  +XIC(Fault_Reset) XIO(Jam_Eye) OTU(Jam_Fault);
  ```
- **changed** `MainProgram/Scale/network 1`
  ```diff
  @@ -1,4 +1,4 @@
   // Speed from the drive
   IF Conv_Run THEN
  -    Belt1.Speed := Raw * 0.01;
  +    Belt1.Speed := Raw * 0.02;
   END_IF;
  ```
- **changed** `MainProgram/Sequence/network 1`
  ```diff
  @@ -5,5 +5,5 @@
   Transition Go
     Condition
  -    | Belt1.Speed < 0.1
  +    | Belt1.Speed < 0.2
   Link Go -> Running
   Link Idle -> Go
  ```

### Global tags

- **changed** `Jam_Eye` address: `Local:1:I.Data.0` → `Local:1:I.Data.4`
- **changed** `Max_Speed` initial: `1.5` → `1.8`

### Tag values

What these tags held when the export was made. A running controller changes them by itself, so check only the setpoints.

<details><summary>1 value</summary>

- **changed** `MainProgram/Jam_Timer` value
  ```diff
  @@ -1,2 +1,2 @@
   PRE = 3000
  -ACC = 120
  +ACC = 2210
  ```

</details>
