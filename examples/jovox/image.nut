eve.Plugins().load(getenv("JOVOX_PLUGIN"));
local count = eve.JoVox().generateImage(getenv("JOVOX_WEIGHTS"), getenv("DINOV3_DIR"),
                                       getenv("JOVOX_IMAGE"), getenv("JOVOX_OUTPUT"));
print("JoVox image output: " + count + " occupied cells\n");
