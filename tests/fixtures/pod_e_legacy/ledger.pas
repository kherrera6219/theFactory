unit LedgerUnit;

interface
uses SysUtils, Vcl.Forms;

type
  TForm1 = class(TForm)
    procedure ComputeBalance(Amount: Double);
  end;

implementation

procedure TForm1.ComputeBalance(Amount: Double);
begin
  writeln('Balance updated');
end;

end.
