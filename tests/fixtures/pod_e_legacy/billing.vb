Attribute VB_Name = "BillingModule"
Option Explicit

Public Sub Main()
    On Error GoTo ErrHandler
    Dim conn As Object
    Dim total As Variant
    Set conn = CreateObject("ADODB.Connection")
    total = 100.5
    Exit Sub
ErrHandler:
    MsgBox "Billing error"
End Sub
