// JoVox-64 PointEmbed, corresponding to voxelgen/network/backbone.py.
// u contains normalized cell centres [N,3]. PyTorch linear weights use [out,in].
function jovoxPointEmbed(tf, u, w0, b0, w1, b1) {
    local rows = u.getDim0();
    local bands = tf.zeros2(1, 10);
    for (local i = 0; i < 10; i += 1)
        bands.set(i, 6.283185307179586 * (1 << i));
    local phases = tf.matmul(tf.reshape2(u, rows * 3, 1), bands);
    local angles = tf.reshape2(phases, rows, 30);
    local features = tf.concat3(u, tf.sin(angles), tf.cos(angles), 1);
    local hidden = tf.silu(tf.add(tf.matmul(features, tf.transpose(w0)), b0));
    return tf.add(tf.matmul(hidden, tf.transpose(w1)), b1);
}

function checkPointEmbed() {
    local tf = eve.TF();
    local u = tf.fill2(1, 3, 0.125);
    local w0 = tf.zeros2(2, 63);
    w0.set(3, 1.0);            // sin(2*pi*x)
    w0.set(63 + 34, 1.0);      // cos(4*pi*x)
    local result = jovoxPointEmbed(tf, u, w0, tf.zeros1(2), tf.ones2(1, 2), tf.ones1(1));
    local value = result.get2(0, 0);
    if (!(value > 1.4734 && value < 1.4737))
        throw "JoVox PointEmbed mismatch: " + value;
    print("JoVox PointEmbed passed: " + value + "\n");
}
checkPointEmbed();
