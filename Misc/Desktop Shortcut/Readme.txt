Pull V1.8.5 from Git, then copy the Misc folder and paste it into inside V1.8.4. After that, follow the below steps.

Step 1: Copy the .desktop file from the CubexApp_MVP/MISC folder and give execute permission to the start_mvp15.sh file.

    chmod +x start_mvp15.sh

Step 2: Open the Raspberry Pi terminal, go to the Desktop folder, and paste the .desktop file.

    cd Desktop/MVP1.5_Application.desktop

Step 3: After pasting the file, open it and update the source code path.

    vi MVP1.5_Application.desktop

    Update the following path:

        Script file path:

          CubexApp_MVP/Misc/start_mvp15.sh

    Finally, update the Exec line like below:

        Exec=/home/CUBE-X/CubexLatest/v1.8.4/CubexApp_MVP/Misc/start_mvp15.sh

step 4: Open the script file and update the source code path where it is present

    vi start_mvp15.sh

    update the source code path:
    
        APP_DIR="/home/CUBE-X/CubexLatest/v1.8.4/CubexApp_MVP"

    Final script
		#!/bin/bash

		APP_DIR="/home/CUBE-X/CubexLatest/v1.8.4/CubexApp_MVP"
		PYTHON="$APP_DIR/venv/bin/python"
		APP="$APP_DIR/app.py"

		cd "$APP_DIR" || exit 1

		exec "$PYTHON" "$APP" "1.5"

step5: After configure all the above steps to launch the app.        

Note: This is only a sample path. Please update the start_mvp15.sh file path based on the location where the file is copied.