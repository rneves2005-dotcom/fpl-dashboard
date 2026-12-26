Attribute VB_Name = "DBRefresh"
' Squads_2026_v2.xlsm  —  one-click refresh from the SQLite database.
' Reads Squads_Data.xlsx (generated from squads.db by the editor's "Sync to
' Excel") into the Players5 / Clubs / Countries / Division tables, then refreshes
' every pivot. Pivots, slicers and layout are left untouched.
'
' Mac note: the workbook lives in OneDrive, so ThisWorkbook.Path is a
' d.docs.live.net URL. We read the LOCAL CloudStorage copy directly (no cloud
' round-trip, works even when OneDrive upload is blocked). Environ("HOME") is the
' sandbox container on Mac, so the path is built from "/Users/" & Environ("USER").
' If the local open fails for any reason, we fall back to the OneDrive URL.
Option Explicit

Sub RefreshFromDB()
    Dim src As Workbook, p As String
    p = LocalDataPath()
    Application.ScreenUpdating = False: Application.DisplayAlerts = False: Application.Calculation = xlCalculationManual
    On Error GoTo Failed
    Set src = OpenData(p)
    If src Is Nothing Then Err.Raise 5, , "Could not open Squads_Data.xlsx. Run 'Sync to Excel' in the editor first."
    LoadTable src, "Players", "Players5"
    LoadTable src, "Clubs", "Clubs"
    LoadTable src, "Countries", "Countries"
    LoadTable src, "Division", "Division"
    src.Close SaveChanges:=False
    Set src = Nothing
    On Error Resume Next
    Dim pc As PivotCache
    For Each pc In ThisWorkbook.PivotCaches: pc.Refresh: Next pc
    On Error GoTo 0
    Application.Calculation = xlCalculationAutomatic: Application.DisplayAlerts = True: Application.ScreenUpdating = True
    MsgBox "Pivots refreshed from the database.", vbInformation
    Exit Sub
Failed:
    On Error Resume Next
    If Not src Is Nothing Then src.Close SaveChanges:=False
    Application.Calculation = xlCalculationAutomatic: Application.DisplayAlerts = True: Application.ScreenUpdating = True
    MsgBox "Refresh failed (error " & Err.Number & "): " & Err.Description, vbExclamation
End Sub

' Build the real local path to the OneDrive mirror of Squads_Data.xlsx.
' ThisWorkbook.Path is a d.docs.live.net URL; map it to the local CloudStorage
' folder. Environ("HOME") is sandboxed on Mac, so build from "/Users/" & USER.
Private Function LocalDataPath() As String
    Dim base As String, rel As String
    base = ThisWorkbook.Path
    If LCase(Left(base, 4)) = "http" Then
        rel = Mid(base, InStr(base, "live.net/") + 9)       ' "<cid>/Claude/DB"
        If InStr(rel, "/") > 0 Then rel = Mid(rel, InStr(rel, "/") + 1)  ' "Claude/DB"
        LocalDataPath = "/Users/" & Environ("USER") & "/Library/CloudStorage/OneDrive-Personal/" & rel & "/Squads_Data.xlsx"
    Else
        LocalDataPath = base & Application.PathSeparator & "Squads_Data.xlsx"
    End If
End Function

' Open the data file read-only: local CloudStorage copy first, OneDrive URL as a
' fallback. (Verified: Mac Excel opens the local path directly, no grant needed.)
Private Function OpenData(localPath As String) As Workbook
    On Error Resume Next
    Set OpenData = Workbooks.Open(localPath, ReadOnly:=True)
    If OpenData Is Nothing Then
        Set OpenData = Workbooks.Open(ThisWorkbook.Path & "/Squads_Data.xlsx", ReadOnly:=True)
    End If
    On Error GoTo 0
End Function

' Replace a table's contents with the source sheet's used range (header + rows).
' Uses ClearContents + Resize so no sheet rows are deleted (no prompt, no shift).
Private Sub LoadTable(src As Workbook, srcSheet As String, tblName As String)
    Dim lo As ListObject: Set lo = FindTable(tblName)
    If lo Is Nothing Then Err.Raise 5, , "Table '" & tblName & "' not found"
    Dim ss As Worksheet: Set ss = src.Worksheets(srcSheet)
    Dim lastRow As Long, lastCol As Long
    lastRow = ss.Cells(ss.Rows.Count, 1).End(xlUp).Row
    lastCol = ss.Cells(1, ss.Columns.Count).End(xlToLeft).Column
    Dim data As Variant
    data = ss.Range(ss.Cells(1, 1), ss.Cells(lastRow, lastCol)).Value
    Dim nRows As Long, nCols As Long
    nRows = UBound(data, 1): nCols = UBound(data, 2)
    Dim tl As Range: Set tl = lo.HeaderRowRange.Cells(1, 1)
    If Not lo.DataBodyRange Is Nothing Then lo.DataBodyRange.ClearContents
    lo.Resize tl.Resize(nRows, nCols)
    tl.Resize(nRows, nCols).Value = data
End Sub

Private Function FindTable(nm As String) As ListObject
    Dim ws As Worksheet, lo As ListObject
    For Each ws In ThisWorkbook.Worksheets
        For Each lo In ws.ListObjects
            If lo.Name = nm Then Set FindTable = lo: Exit Function
        Next lo
    Next ws
End Function
