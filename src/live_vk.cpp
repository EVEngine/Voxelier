#include "live.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <vulkan/vulkan.hpp>
namespace live {
constexpr uint32_t vert[] = {
#include "live_vert.inc"
};
constexpr uint32_t frag[] = {
#include "live_frag.inc"
};
struct Buffer {
  vk::UniqueDeviceMemory memory;
  vk::UniqueBuffer buffer;
  uint64_t bytes = 0;
  uint32_t count = 0;
};
struct Image {
  vk::UniqueDeviceMemory memory;
  vk::UniqueImage image;
  vk::UniqueImageView view;
};
struct Renderer::Impl {
  vk::UniqueInstance instance;
  vk::PhysicalDevice gpu;
  vk::UniqueDevice dev;
  vk::Queue queue;
  vk::UniqueCommandPool commands;
  vk::CommandBuffer cmd;
  vk::UniqueRenderPass pass;
  vk::UniquePipelineLayout layout;
  vk::UniquePipeline pipeline;
  Image color, depth;
  vk::UniqueFramebuffer fb;
  Geometry read;
  uint64_t fixed = 0;
  bool budget = false;
  vk::UniqueDeviceMemory alloc(vk::MemoryRequirements req,
                               vk::MemoryPropertyFlags flags) {
    auto props = gpu.getMemoryProperties();
    for (uint32_t i = 0; i < props.memoryTypeCount; i++)
      if ((req.memoryTypeBits & (1u << i)) &&
          (props.memoryTypes[i].propertyFlags & flags) == flags)
        return dev->allocateMemoryUnique({req.size, i});
    throw std::runtime_error("missing Vulkan memory type");
  }
  Geometry buffer(uint64_t n, vk::BufferUsageFlags usage, bool local,
                  uint64_t limit = UINT64_MAX) {
    auto b = std::make_shared<Buffer>();
    b->buffer = dev->createBufferUnique({{}, n, usage});
    auto req = dev->getBufferMemoryRequirements(*b->buffer);
    if (req.size > limit)
      return {};
    b->bytes = req.size;
    b->memory =
        alloc(req, local ? vk::MemoryPropertyFlagBits::eDeviceLocal
                         : vk::MemoryPropertyFlagBits::eHostVisible |
                               vk::MemoryPropertyFlagBits::eHostCoherent);
    dev->bindBufferMemory(*b->buffer, *b->memory, 0);
    return b;
  }
  void image(Image &target, vk::Format fmt, vk::ImageUsageFlags usage,
             vk::ImageAspectFlags aspect) {
    target.image = dev->createImageUnique({{},
                                           vk::ImageType::e2D,
                                           fmt,
                                           {width, height, 1},
                                           1,
                                           1,
                                           vk::SampleCountFlagBits::e1,
                                           vk::ImageTiling::eOptimal,
                                           usage});
    auto req = dev->getImageMemoryRequirements(*target.image);
    fixed += req.size;
    target.memory = alloc(req, vk::MemoryPropertyFlagBits::eDeviceLocal);
    dev->bindImageMemory(*target.image, *target.memory, 0);
    target.view = dev->createImageViewUnique({{},
                                              *target.image,
                                              vk::ImageViewType::e2D,
                                              fmt,
                                              {},
                                              {aspect, 0, 1, 0, 1}});
  }
  void begin() {
    cmd.reset();
    cmd.begin({vk::CommandBufferUsageFlagBits::eOneTimeSubmit});
  }
  void submit() {
    cmd.end();
    vk::SubmitInfo s(0, nullptr, nullptr, 1, &cmd);
    queue.submit(s);
    queue.waitIdle();
  }
  Impl() {
    vk::ApplicationInfo app("Voxelier Live", 1, "EVEngine", 1,
                            VK_API_VERSION_1_1);
    instance = vk::createInstanceUnique({{}, &app});
    uint32_t family = 0;
    int best = -1;
    for (auto candidate : instance->enumeratePhysicalDevices()) {
      auto props = candidate.getProperties();
      if (props.apiVersion < VK_API_VERSION_1_1)
        continue;
      auto qs = candidate.getQueueFamilyProperties();
      for (unsigned i = 0; i < qs.size(); i++)
        if (qs[i].queueFlags & vk::QueueFlagBits::eGraphics) {
          int rank =
              props.deviceType == vk::PhysicalDeviceType::eDiscreteGpu     ? 2
              : props.deviceType == vk::PhysicalDeviceType::eIntegratedGpu ? 1
                                                                           : 0;
          if (rank > best) {
            gpu = candidate;
            best = rank;
            family = i;
          }
          break;
        }
    }
    check(bool(gpu), "no Vulkan 1.1 graphics device");
    for (auto &ext : gpu.enumerateDeviceExtensionProperties())
      if (std::strcmp(ext.extensionName, VK_EXT_MEMORY_BUDGET_EXTENSION_NAME) ==
          0)
        budget = true;
    float priority = 1;
    vk::DeviceQueueCreateInfo q({}, family, 1, &priority);
    const char *ext = VK_EXT_MEMORY_BUDGET_EXTENSION_NAME;
    dev = gpu.createDeviceUnique(
        {{}, 1, &q, 0, nullptr, budget ? 1u : 0u, budget ? &ext : nullptr});
    queue = dev->getQueue(family, 0);
    commands = dev->createCommandPoolUnique(
        {vk::CommandPoolCreateFlagBits::eResetCommandBuffer, family});
    cmd = dev->allocateCommandBuffers(
        {*commands, vk::CommandBufferLevel::ePrimary, 1})[0];
    auto rgba = vk::Format::eR8G8B8A8Unorm, df = vk::Format::eD32Sfloat;
    image(color, rgba,
          vk::ImageUsageFlagBits::eColorAttachment |
              vk::ImageUsageFlagBits::eTransferSrc,
          vk::ImageAspectFlagBits::eColor);
    image(depth, df, vk::ImageUsageFlagBits::eDepthStencilAttachment,
          vk::ImageAspectFlagBits::eDepth);
    read = buffer(width * height * 4, vk::BufferUsageFlagBits::eTransferDst,
                  false);
    fixed += read->bytes;
    vk::AttachmentDescription attachments[2];
    for (int i = 0; i < 2; i++) {
      auto &a = attachments[i];
      a.format = i ? df : rgba;
      a.samples = vk::SampleCountFlagBits::e1;
      a.loadOp = vk::AttachmentLoadOp::eClear;
      a.storeOp =
          i ? vk::AttachmentStoreOp::eDontCare : vk::AttachmentStoreOp::eStore;
      a.stencilLoadOp = vk::AttachmentLoadOp::eDontCare;
      a.stencilStoreOp = vk::AttachmentStoreOp::eDontCare;
      a.finalLayout = i ? vk::ImageLayout::eDepthStencilAttachmentOptimal
                        : vk::ImageLayout::eTransferSrcOptimal;
    }
    vk::AttachmentReference cr(0, vk::ImageLayout::eColorAttachmentOptimal),
        dr(1, vk::ImageLayout::eDepthStencilAttachmentOptimal);
    vk::SubpassDescription sub({}, vk::PipelineBindPoint::eGraphics, 0, nullptr,
                               1, &cr, nullptr, &dr);
    vk::SubpassDependency dep(0, VK_SUBPASS_EXTERNAL,
                              vk::PipelineStageFlagBits::eColorAttachmentOutput,
                              vk::PipelineStageFlagBits::eTransfer,
                              vk::AccessFlagBits::eColorAttachmentWrite,
                              vk::AccessFlagBits::eTransferRead);
    pass = dev->createRenderPassUnique({{}, 2, attachments, 1, &sub, 1, &dep});
    vk::ImageView views[] = {*color.view, *depth.view};
    fb = dev->createFramebufferUnique({{}, *pass, 2, views, width, height, 1});
    vk::PushConstantRange range(vk::ShaderStageFlagBits::eVertex, 0, 64);
    vk::PushConstantRange ranges[]{
        range, {vk::ShaderStageFlagBits::eFragment, 64, 64}};
    layout = dev->createPipelineLayoutUnique({{}, 0, nullptr, 2, ranges});
    auto vs = dev->createShaderModuleUnique({{}, sizeof(vert), vert});
    auto fs = dev->createShaderModuleUnique({{}, sizeof(frag), frag});
    vk::PipelineShaderStageCreateInfo shaders[] = {
        {{}, vk::ShaderStageFlagBits::eVertex, *vs, "main"},
        {{}, vk::ShaderStageFlagBits::eFragment, *fs, "main"}};
    vk::VertexInputBindingDescription bind(0, sizeof(Quad),
                                           vk::VertexInputRate::eInstance);
    vk::VertexInputAttributeDescription attr(0, 0,
                                             vk::Format::eR32G32B32A32Uint, 0);
    vk::PipelineVertexInputStateCreateInfo input({}, 1, &bind, 1, &attr);
    vk::PipelineInputAssemblyStateCreateInfo ia(
        {}, vk::PrimitiveTopology::eTriangleList);
    vk::Viewport vp(0, 0, width, height, 0, 1);
    vk::Rect2D rect({0, 0}, {width, height});
    vk::PipelineViewportStateCreateInfo view({}, 1, &vp, 1, &rect);
    vk::PipelineRasterizationStateCreateInfo raster;
    raster.lineWidth = 1;
    vk::PipelineMultisampleStateCreateInfo ms;
    vk::PipelineDepthStencilStateCreateInfo ds({}, true, true,
                                               vk::CompareOp::eLess);
    vk::PipelineColorBlendAttachmentState ca;
    ca.colorWriteMask = vk::ColorComponentFlags(15);
    vk::PipelineColorBlendStateCreateInfo blend({}, false, vk::LogicOp::eCopy,
                                                1, &ca);
    pipeline =
        dev->createGraphicsPipelineUnique(
               {}, vk::GraphicsPipelineCreateInfo(
                       {}, 2, shaders, &input, &ia, nullptr, &view, &raster,
                       &ms, &ds, &blend, nullptr, *layout, *pass))
            .value;
  }
};
Renderer::Renderer() : p(std::make_unique<Impl>()) {}
Renderer::~Renderer() = default;
uint32_t Renderer::count(const Geometry &b) const { return b->count; }
uint64_t Renderer::bytes(const Geometry &b) const { return b ? b->bytes : 0; }
Geometry Renderer::upload(const Mesh &mesh, uint64_t available) {
  size_t n = mesh.size() * sizeof(Quad);
  auto dst = p->buffer(n,
                       vk::BufferUsageFlagBits::eTransferDst |
                           vk::BufferUsageFlagBits::eVertexBuffer,
                       true, available);
  if (!dst)
    return {};
  auto src = p->buffer(n, vk::BufferUsageFlagBits::eTransferSrc, false);
  std::memcpy(p->dev->mapMemory(*src->memory, 0, n), mesh.data(), n);
  p->dev->unmapMemory(*src->memory);
  p->begin();
  p->cmd.copyBuffer(*src->buffer, *dst->buffer, vk::BufferCopy(0, 0, n));
  vk::MemoryBarrier barrier(vk::AccessFlagBits::eTransferWrite,
                            vk::AccessFlagBits::eVertexAttributeRead);
  p->cmd.pipelineBarrier(vk::PipelineStageFlagBits::eTransfer,
                         vk::PipelineStageFlagBits::eVertexInput, {}, barrier,
                         {}, {});
  p->submit();
  dst->count = uint32_t(mesh.size());
  return dst;
}
std::vector<unsigned char> Renderer::draw(const glm::mat4 &vp,
                                          const std::vector<Geometry> &list,
                                          const glm::vec4 *boxes) {
  p->begin();
  vk::ClearValue clear[] = {
      vk::ClearColorValue(std::array<float, 4>{.53f, .74f, .85f, 1}),
      vk::ClearDepthStencilValue(1, 0)};
  p->cmd.beginRenderPass(
      {*p->pass, *p->fb, {{0, 0}, {width, height}}, 2, clear},
      vk::SubpassContents::eInline);
  p->cmd.bindPipeline(vk::PipelineBindPoint::eGraphics, *p->pipeline);
  p->cmd.pushConstants(*p->layout, vk::ShaderStageFlagBits::eVertex, 0, 64,
                       &vp);
  p->cmd.pushConstants(*p->layout, vk::ShaderStageFlagBits::eFragment, 64, 64,
                       boxes);
  for (auto &b : list) {
    vk::DeviceSize offset = 0;
    p->cmd.bindVertexBuffers(0, 1, &*b->buffer, &offset);
    p->cmd.draw(6, b->count, 0, 0);
  }
  p->cmd.endRenderPass();
  vk::BufferImageCopy copy(0, 0, 0, {vk::ImageAspectFlagBits::eColor, 0, 0, 1},
                           {0, 0, 0}, {width, height, 1});
  p->cmd.copyImageToBuffer(*p->color.image,
                           vk::ImageLayout::eTransferSrcOptimal,
                           *p->read->buffer, copy);
  p->submit();
  std::vector<unsigned char> data(width * height * 4);
  std::memcpy(data.data(), p->dev->mapMemory(*p->read->memory, 0, data.size()),
              data.size());
  p->dev->unmapMemory(*p->read->memory);
  return data;
}
Json Renderer::stats() const {
  Json info = {{"device", p->gpu.getProperties().deviceName.data()},
               {"fixedBytes", p->fixed}};
  if (p->budget) {
    auto data = p->gpu.getMemoryProperties2<
        vk::PhysicalDeviceMemoryProperties2,
        vk::PhysicalDeviceMemoryBudgetPropertiesEXT>();
    auto &props =
        data.get<vk::PhysicalDeviceMemoryProperties2>().memoryProperties;
    auto &ext = data.get<vk::PhysicalDeviceMemoryBudgetPropertiesEXT>();
    uint64_t usage = 0, budget = 0;
    for (unsigned i = 0; i < props.memoryHeapCount; i++)
      if (props.memoryHeaps[i].flags & vk::MemoryHeapFlagBits::eDeviceLocal) {
        usage += ext.heapUsage[i];
        budget += ext.heapBudget[i];
      }
    info["heapUsage"] = usage;
    info["heapBudget"] = budget;
  }
  return info;
}
} // namespace live
