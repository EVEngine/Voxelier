// Run as a headless EVEngine root script. Paths are supplied by the caller.
function requiredEnv(key) {
    local value = getenv(key);
    if (value == null || value.len() == 0) throw "Missing " + key;
    return value;
}
local plugin = requiredEnv("JOVOX_PLUGIN");
local weights = requiredEnv("JOVOX_WEIGHTS");
local output = requiredEnv("JOVOX_OUTPUT");
eve.Plugins().load(plugin);
local occupied = eve.JoVox().generate(weights, output, 1.5);
print("JoVox verified " + occupied + " occupied cells on the 64 cubed grid\n");
