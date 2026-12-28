# Shows one Windows notification. $payload is Base64 JSON set by present.py.
# Prints "shown", or "quiet" when a terminal is already in front.
& {
    $data = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payload)) | ConvertFrom-Json
    $front = ''
    if ($data.check -or $data.test) {
        try {
            Add-Type -Namespace NotifyMe -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern int GetWindowThreadProcessId(IntPtr h, out int p);'
            $id = 0
            [void][NotifyMe.Win]::GetWindowThreadProcessId([NotifyMe.Win]::GetForegroundWindow(), [ref]$id)
            $front = (Get-Process -Id $id).ProcessName
        } catch { $front = '' }
    }
    if ($data.test) { "(front window: $front)" }
    elseif (@('WindowsTerminal', 'wezterm-gui', 'alacritty', 'conhost', 'mintty') -contains $front) { 'quiet'; return }
    try {
        [void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
        $xml = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
        $text = $xml.GetElementsByTagName('text')
        [void]$text.Item(0).AppendChild($xml.CreateTextNode($data.title))
        [void]$text.Item(1).AppendChild($xml.CreateTextNode($data.body))
        $audio = $xml.CreateElement('audio')
        if (-not $data.sound) { $audio.SetAttribute('silent', 'true') }
        elseif ($data.needsUser) { $audio.SetAttribute('src', 'ms-winsoundevent:Notification.Reminder') }
        else { $audio.SetAttribute('src', 'ms-winsoundevent:Notification.Default') }
        [void]$xml.DocumentElement.AppendChild($audio)
        $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($xml))
        Start-Sleep -Milliseconds 300
        'shown'
    } catch { 'error' }
}

