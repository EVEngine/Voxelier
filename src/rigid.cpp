#include <Jolt/Jolt.h>

// EVEngine's pinned, double precision Jolt. Input/output positions use voxel
// units.
#include <Jolt/Core/Factory.h>
#include <Jolt/Core/JobSystemSingleThreaded.h>
#include <Jolt/Core/TempAllocator.h>

#include <Jolt/Physics/Body/BodyCreationSettings.h>
#include <Jolt/Physics/Collision/BroadPhase/BroadPhaseLayerInterfaceTable.h>
#include <Jolt/Physics/Collision/BroadPhase/ObjectVsBroadPhaseLayerFilterTable.h>
#include <Jolt/Physics/Collision/EstimateCollisionResponse.h>
#include <Jolt/Physics/Collision/ObjectLayerPairFilterTable.h>
#include <Jolt/Physics/Collision/Shape/BoxShape.h>
#include <Jolt/Physics/Collision/Shape/ConvexHullShape.h>
#include <Jolt/Physics/PhysicsSystem.h>
#include <Jolt/RegisterTypes.h>
#include <cmath>
#include <cstdarg>
#include <iostream>
#include <nlohmann/json.hpp>
using namespace JPH;
using Json = nlohmann::json;
namespace {
constexpr float unit = .20f;
void check(bool ok, const char *why) {
  if (!ok)
    throw std::runtime_error(why);
}
void trace(const char *s, ...) {
  va_list args;
  va_start(args, s);
  vfprintf(stderr, s, args);
  va_end(args);
}
Vec3 vec(const Json &a, float limit = 20000) {
  check(a.is_array() && a.size() == 3, "expected vec3");
  Vec3 v(a.at(0), a.at(1), a.at(2));
  check(v.Abs().ReduceMax() <= limit, "invalid vector");
  return v;
}
struct Contacts : ContactListener {
  struct Hit {
    float impulse = 0;
    size_t source = 0;
    Vec3 normal = Vec3::sZero();
  };
  std::vector<float> limits, peaks;
  std::vector<Hit> hits;
  int impacts = 0, pairs = 0;
  void OnContactAdded(const Body &a, const Body &b, const ContactManifold &m,
                      ContactSettings &settings) override {
    ++impacts;
    if (a.IsDynamic() && b.IsDynamic())
      ++pairs;
    if (!(a.IsDynamic() && b.IsKinematic()) &&
        !(b.IsDynamic() && a.IsKinematic()))
      return;
    auto target = (a.IsDynamic() ? b : a).GetUserData();
    if (!limits[target])
      return;
    CollisionEstimationResult estimate;
    EstimateCollisionResponse(a, b, m, estimate, settings.mCombinedFriction,
                              settings.mCombinedRestitution);
    float impulse = 0;
    for (auto &p : estimate.mImpulses)
      impulse += p.mContactImpulse;
    if (impulse > peaks[target])
      peaks[target] = impulse;
    if (impulse >= limits[target] && impulse > hits[target].impulse)
      hits[target] = {
          impulse, static_cast<size_t>((a.IsDynamic() ? a : b).GetUserData()),
          a.IsDynamic() ? m.mWorldSpaceNormal : -m.mWorldSpaceNormal};
  }
};
Json simulate(const Json &q) {
  BroadPhaseLayerInterfaceTable layers(2, 2);
  layers.MapObjectToBroadPhaseLayer(1, BroadPhaseLayer(1));
  ObjectLayerPairFilterTable filter(2);
  filter.EnableCollision(0, 1);
  filter.EnableCollision(1, 1);
  ObjectVsBroadPhaseLayerFilterTable bp(layers, 2, filter, 2);
  TempAllocatorImpl temp(32 << 20);
  JobSystemSingleThreaded jobs(cMaxPhysicsJobs);
  Contacts listener;
  PhysicsSystem sys;
  sys.Init(16384, 0, 32768, 16384, layers, bp, filter);
  sys.SetContactListener(&listener);
  sys.SetGravity(Vec3(0, 0, -9.81f));
  auto &bi = sys.GetBodyInterface();
  const auto &terrain = q.at("terrain"), &objects = q.at("bodies");
  check(terrain.is_array() && terrain.size() <= 12000 && objects.is_array() &&
            !objects.empty() && objects.size() <= 64,
        "invalid body count");
  for (auto &v : terrain) {
    auto size = vec(v.at(1));
    check(size.ReduceMin() >= 1, "invalid terrain size");
    auto shape = new BoxShape(size * (unit * .5f), .002f);
    BodyCreationSettings b(shape, RVec3(vec(v.at(0)) * unit), Quat::sIdentity(),
                           EMotionType::Static, 0);
    b.mFriction = .75f;
    check(!bi.CreateAndAddBody(b, EActivation::DontActivate).IsInvalid(),
          "terrain allocation failed");
  }
  struct Release {
    int tick;
    Vec3 linear, angular;
  };
  std::vector<Release> releases;
  std::vector<BodyID> ids;
  bool feedback = q.value("feedback", false);
  listener.hits.resize(objects.size());
  listener.peaks.resize(objects.size());
  for (auto &v : objects) {
    auto &points = v.at("points");
    check(points.is_array() && points.size() >= 4 && points.size() <= 8192,
          "invalid hull");
    Array<Vec3> hull;
    for (auto &p : points)
      hull.push_back(vec(p, 64) * unit);
    ConvexHullShapeSettings settings(hull, .012f);
    auto result = settings.Create();
    check(result.IsValid(), "invalid convex hull");
    BodyCreationSettings b(result.Get(), RVec3(vec(v.at("center")) * unit),
                           Quat::sIdentity(), EMotionType::Dynamic, 1);
    b.mLinearVelocity = vec(v.at("velocity"), 100) * unit;
    b.mAngularVelocity = vec(v.at("spin"), 35);
    b.mFriction = v.at("friction");
    b.mRestitution = v.at("bounce");
    float mass = v.at("mass");
    check(mass >= .01f && mass <= 10000 && b.mFriction >= 0 &&
              b.mFriction <= 2 && b.mRestitution >= 0 && b.mRestitution <= 1,
          "invalid physical material");
    b.mOverrideMassProperties = EOverrideMassProperties::CalculateInertia;
    b.mMassPropertiesOverride.mMass = mass;
    b.mAngularDamping = .24f;
    b.mMotionQuality = EMotionQuality::LinearCast;
    int tick = v.value("releaseTick", 0);
    check(tick >= 0 && tick <= 1200, "invalid release tick");
    b.mUserData = ids.size();
    bool held = feedback && v.value("held", false);
    if (held)
      tick = 2401;
    listener.limits.push_back(held ? v.value("impactLimit", 0.f) : 0.f);
    releases.push_back({tick, b.mLinearVelocity, b.mAngularVelocity});
    if (tick) {
      b.mMotionType = EMotionType::Kinematic;
      b.mLinearVelocity = b.mAngularVelocity = Vec3::sZero();
    }
    auto id = bi.CreateAndAddBody(b, tick ? EActivation::DontActivate
                                          : EActivation::Activate);
    check(!id.IsInvalid(), "body allocation failed");
    ids.push_back(id);
  }
  sys.OptimizeBroadPhase();
  Json frames = Json::array();
  auto sample = [&](int tick) {
    Json poses = Json::array();
    for (auto id : ids) {
      auto p = bi.GetPosition(id) / unit;
      auto r = bi.GetRotation(id);
      poses.push_back({p.GetX(), p.GetY(), p.GetZ(), r.GetX(), r.GetY(),
                       r.GetZ(), r.GetW()});
    }
    frames.push_back({{"tick", tick}, {"poses", poses}});
  };
  sample(0);
  std::vector<RVec3> low, high;
  for (auto id : ids) {
    low.push_back(bi.GetPosition(id));
    high.push_back(low.back());
  }
  int tick = 0;
  std::vector<float> rotation(ids.size()), slide(ids.size());
  for (; tick < 2400;) {
    bool pending = false;
    for (size_t i = 0; i < ids.size(); ++i) {
      const auto &release = releases[i];
      if (release.tick > tick && release.tick <= 2400)
        pending = true;
      if (tick && release.tick == tick) {
        bi.SetMotionType(ids[i], EMotionType::Dynamic, EActivation::Activate);
        bi.SetLinearAndAngularVelocity(ids[i], release.linear, release.angular);
      }
    }
    check(sys.Update(1.f / 120, 1, &temp, &jobs) == EPhysicsUpdateError::None,
          "Jolt capacity exceeded");
    ++tick;
    Json events = Json::array();
    for (size_t i = 0; i < ids.size(); ++i) {
      auto &h = listener.hits[i];
      if (h.impulse > 0) {
        events.push_back(
            {{"target", i},
             {"source", h.source},
             {"impulse", h.impulse},
             {"normal", {h.normal.GetX(), h.normal.GetY(), h.normal.GetZ()}}});
        h = {};
      }
    }
    if (!events.empty()) {
      std::cout << Json{{"tick", tick}, {"hits", events}}.dump() << std::endl;
      Json plan;
      check(bool(std::cin >> plan) && plan.is_array(), "expected release plan");
      for (auto &entry : plan) {
        auto i = entry.at("index").get<size_t>();
        auto &r = releases.at(i);
        int when = entry.at("tick");
        check(r.tick == 2401 && when >= tick && when < 2400,
              "invalid feedback release");
        r.tick = when;
        r.linear = vec(entry.at("velocity"), 100) * unit;
        listener.limits[i] = 0;
        pending = true;
      }
    }
    bool active = pending;
    for (size_t i = 0; i < ids.size(); ++i) {
      auto id = ids[i];
      active |= bi.IsActive(id);
      const auto pos = bi.GetPosition(id);
      low[i] = RVec3::sMin(low[i], pos);
      high[i] = RVec3::sMax(high[i], pos);
      rotation[i] += bi.GetAngularVelocity(id).Length() / 120;
      auto v = bi.GetLinearVelocity(id);
      slide[i] += std::hypot(v.GetX(), v.GetY()) / (120 * unit);
    }
    if (tick % 12 == 0 || !active)
      sample(tick);
    if (!active)
      break;
  }
  for (auto id : ids)
    check(!bi.IsActive(id), "body did not sleep within 20 seconds");
  Json paths = Json::array();
  for (size_t i = 0; i < ids.size(); ++i) {
    auto a = low[i] / unit, b = high[i] / unit;
    paths.push_back(
        {a.GetX(), a.GetY(), a.GetZ(), b.GetX(), b.GetY(), b.GetZ()});
  }
  return {{"backend", "Jolt"},
          {"feedback", feedback},
          {"peakImpulses", listener.peaks},
          {"pathBounds", paths},
          {"hz", 120},
          {"ticks", tick},
          {"contacts", listener.impacts},
          {"dynamicContacts", listener.pairs},
          {"rotation", rotation},
          {"horizontalTravel", slide},
          {"frames", frames}};
}
} // namespace
int main() {
  RegisterDefaultAllocator();
  Trace = trace;
  Factory::sInstance = new Factory();
  RegisterTypes();
  int status = 0;
  try {
    Json q;
    std::cin >> q;
    std::cout << simulate(q).dump() << std::endl;
  } catch (const std::exception &e) {
    std::cerr << e.what() << std::endl;
    status = 1;
  }
  UnregisterTypes();
  delete Factory::sInstance;
  Factory::sInstance = nullptr;
  return status;
}
