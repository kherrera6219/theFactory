with Ada.Text_IO; use Ada.Text_IO;

procedure Controller is
   subtype Percent is Integer range 0 .. 100;
   task type Sensor_Loop;
   task body Sensor_Loop is
   begin
      Put_Line("Loop running");
   end Sensor_Loop;
   Level : Percent := 50;
begin
   null;
end Controller;
