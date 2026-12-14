-- JGPix Player: the icon that starts JGPix in Player mode (docs/player.md). Made into an app by desktop/build-mac.sh.
-- The folder is JGPix Player in the home folder (or nouPix Player, from before), else one chosen once and remembered.
-- Hold Option while it opens to choose another.
use framework "AppKit"
use scripting additions

property domain : "io.github.justingeller.jgpix.player"

on run
	if (do shell script "pgrep -f '[J]GPix.app/Contents/MacOS/JGPix' || true") is not "" then
		display dialog "JGPix is already open. Quit it, then open JGPix Player again." with title "JGPix Player" buttons {"OK"} default button 1
		return
	end if
	set optionKey to ((current application's NSEvent's modifierFlags()) div 524288) mod 2 is 1
	set folderPath to ""
	if not optionKey then set folderPath to findFolder()
	if folderPath is "" then
		try
			set folderPath to POSIX path of (choose folder with prompt "Choose the player's folder: the one with your show (.noupix) and schedule.csv in it.")
		on error number -128
			return
		end try
		do shell script "defaults write " & domain & " folder " & quoted form of folderPath
	end if
	-- the JGPix next to this icon, else wherever it is installed
	set here to do shell script "dirname " & quoted form of (POSIX path of (path to me))
	try
		do shell script "open -a " & quoted form of (here & "/JGPix.app") & " --args " & quoted form of ("--player=" & folderPath)
	on error
		try
			do shell script "open -b io.github.justingeller.jgpix --args " & quoted form of ("--player=" & folderPath)
		on error
			display dialog "JGPix isn't installed. Drag JGPix to Applications first." with title "JGPix Player" buttons {"OK"} default button 1
		end try
	end try
end run

on findFolder()
	return do shell script "f=$(defaults read " & domain & " folder 2>/dev/null); for d in \"$f\" \"$HOME/JGPix Player\" \"$HOME/nouPix Player\"; do if [ -n \"$d\" ] && [ -d \"$d\" ]; then echo \"$d\"; exit; fi; done"
end findFolder
