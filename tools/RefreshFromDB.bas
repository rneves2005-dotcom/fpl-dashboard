Attribute VB_Name = "DBRefresh"
' Squads_2026_v2.xlsm  —  one-click refresh from the SQLite database.
' Reads Squads_Data.xlsx (generated from squads.db, sitting next to this
' workbook) into the Players5 / Clubs / Countries / Division tables, then
' refreshes every pivot. Pivots, slicers and layout are left untouched.
Option Explicit

Sub RefreshFromDB()
    Dim src As Workbook, p As String
    p = ThisWorkbook.Path & Application.PathSeparator & "Squads_Data.xlsx"
    If Dir(p) = "" Then MsgBox "Squads_Data.xlsx not found next to this workbook.", vbExclamation: Exit Sub
    Application.ScreenUpdating = False: Application.Calculation = xlCalculationManual
    Set src = Workbooks.Open(p, ReadOnly:=True)
    LoadTable src, "Players", "Players5"
    LoadTable src, "Clubs", "Clubs"
    LoadTable src, "Countries", "Countries"
    LoadTable src, "Division", "Division"
    src.Close SaveChanges:=False
    Dim pc As PivotCache
    For Each pc In ThisWorkbook.PivotCaches: On Error Resume Next: pc.Refresh: On Error GoTo 0: Next pc
    Application.Calculation = xlCalculationAutomatic: Application.ScreenUpdating = True
    MsgBox "Pivots refreshed from the database.", vbInformation
End Sub

Private Sub LoadTable(src As Workbook, srcSheet As String, tblName As String)
    Dim lo As ListObject: Set lo = FindTable(tblName)
    If lo Is Nothing Then MsgBox "Table '" & tblName & "' not found.", vbExclamation: Exit Sub
    Dim ss As Worksheet: Set ss = src.Worksheets(srcSheet)
    Dim lastRow As Long, lastCol As Long
    lastRow = ss.Cells(ss.Rows.Count, 1).End(xlUp).Row
    lastCol = ss.Cells(1, ss.Columns.Count).End(xlToLeft).Column
    Dim data As Variant
    data = ss.Range(ss.Cells(1, 1), ss.Cells(lastRow, lastCol)).Value
    If Not lo.DataBodyRange Is Nothing Then lo.DataBodyRange.Delete
    Dim tl As Range: Set tl = lo.HeaderRowRange.Cells(1, 1)
    tl.Resize(UBound(data, 1), UBound(data, 2)).Value = data
    lo.Resize tl.Resize(UBound(data, 1), UBound(data, 2))
End Sub

Private Function FindTable(nm As String) As ListObject
    Dim ws As Worksheet, lo As ListObject
    For Each ws In ThisWorkbook.Worksheets
        For Each lo In ws.ListObjects
            If lo.Name = nm Then Set FindTable = lo: Exit Function
        Next lo
    Next ws
End Function
