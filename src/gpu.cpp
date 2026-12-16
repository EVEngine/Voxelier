#include "render.hpp"
#include <array>
#include <cstring>
#include <stdexcept>
#define VULKAN_HPP_DISPATCH_LOADER_DYNAMIC 1
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.hpp>
VULKAN_HPP_DEFAULT_DISPATCH_LOADER_DYNAMIC_STORAGE
namespace voxelier
{
namespace
{
constexpr uint32_t shader[] = {
#include "voxelier_spirv.inc"
};
struct Storage
{
    vk::UniqueDeviceMemory memory;
    vk::UniqueBuffer buffer;
    vk::DescriptorBufferInfo info;
    Storage(vk::PhysicalDevice gpu, vk::Device dev, size_t bytes, const void *src)
    {
        if (bytes > gpu.getProperties().limits.maxStorageBufferRange)
            throw std::runtime_error("GPU storage buffer limit");
        buffer =
            dev.createBufferUnique({{}, bytes, vk::BufferUsageFlagBits::eStorageBuffer, vk::SharingMode::eExclusive});
        auto req = dev.getBufferMemoryRequirements(*buffer);
        auto props = gpu.getMemoryProperties();
        auto flags = vk::MemoryPropertyFlagBits::eHostVisible | vk::MemoryPropertyFlagBits::eHostCoherent;
        for (uint32_t i = 0; i < props.memoryTypeCount; i++)
        {
            if ((req.memoryTypeBits & (1u << i)) && (props.memoryTypes[i].propertyFlags & flags) == flags)
            {
                memory = dev.allocateMemoryUnique({req.size, i});
                break;
            }
        }
        if (!memory)
            throw std::runtime_error("no coherent Vulkan memory");
        dev.bindBufferMemory(*buffer, *memory, 0);
        info = vk::DescriptorBufferInfo(*buffer, 0, bytes);
        if (src)
        {
            std::memcpy(dev.mapMemory(*memory, 0, bytes), src, bytes);
            dev.unmapMemory(*memory);
        }
    }
};
} // namespace
std::string gpuRender(const Scene &scene, Pixels &pixels, int samples)
{
    VULKAN_HPP_DEFAULT_DISPATCHER.init();
    vk::ApplicationInfo app("Voxelier", 1, "Voxelier", 1, VK_API_VERSION_1_1);
    auto instance = vk::createInstanceUnique({{}, &app});
    VULKAN_HPP_DEFAULT_DISPATCHER.init(*instance);
    vk::PhysicalDevice gpu;
    uint32_t family = 0;
    int best = -1;
    for (auto candidate : instance->enumeratePhysicalDevices())
    {
        auto props = candidate.getProperties();
        if (props.apiVersion < VK_API_VERSION_1_1)
            continue;
        auto queues = candidate.getQueueFamilyProperties();
        for (uint32_t i = 0; i < queues.size(); i++)
            if (queues[i].queueFlags & vk::QueueFlagBits::eCompute)
            {
                int score = props.deviceType == vk::PhysicalDeviceType::eDiscreteGpu     ? 2
                            : props.deviceType == vk::PhysicalDeviceType::eIntegratedGpu ? 1
                                                                                         : 0;
                if (score > best)
                {
                    best = score;
                    gpu = candidate;
                    family = i;
                }
                break;
            }
    }
    if (!gpu)
        throw std::runtime_error("no Vulkan 1.1 compute queue");
    float priority = 1;
    vk::DeviceQueueCreateInfo q({}, family, 1, &priority);
    auto device = gpu.createDeviceUnique({{}, 1, &q});
    VULKAN_HPP_DEFAULT_DISPATCHER.init(*device);
    auto queue = device->getQueue(family, 0);
    Storage grid(gpu, *device, scene.grid.size() * 4, scene.grid.data());
    Storage mats(gpu, *device, scene.data.size() * 16, scene.data.data());
    Storage image(gpu, *device, pixels.size() * 16, nullptr);
    auto compute = vk::ShaderStageFlagBits::eCompute;
    auto type = vk::DescriptorType::eStorageBuffer;
    std::array<vk::DescriptorSetLayoutBinding, 3> bindings;
    for (uint32_t i = 0; i < 3; i++)
        bindings[i] = vk::DescriptorSetLayoutBinding(i, type, 1, compute);
    auto layout = device->createDescriptorSetLayoutUnique({{}, bindings});
    vk::DescriptorPoolSize poolSize(type, 3);
    auto pool = device->createDescriptorPoolUnique({{}, 1, 1, &poolSize});
    auto set = device->allocateDescriptorSets({*pool, 1, &*layout})[0];
    std::array<vk::WriteDescriptorSet, 3> writes;
    std::array<Storage *, 3> buffers{&grid, &mats, &image};
    for (uint32_t i = 0; i < 3; i++)
        writes[i] = vk::WriteDescriptorSet(set, i, 0, 1, type, nullptr, &buffers[i]->info);
    device->updateDescriptorSets(writes, {});
    vk::PushConstantRange range(compute, 0, sizeof(Params));
    auto pipelineLayout = device->createPipelineLayoutUnique({{}, 1, &*layout, 1, &range});
    auto module = device->createShaderModuleUnique({{}, sizeof(shader), shader});
    vk::PipelineShaderStageCreateInfo stage({}, compute, *module, "main");
    auto pipeline =
        device->createComputePipelineUnique({}, vk::ComputePipelineCreateInfo({}, stage, *pipelineLayout)).value;
    auto commands = device->createCommandPoolUnique({vk::CommandPoolCreateFlagBits::eResetCommandBuffer, family});
    auto cmd = device->allocateCommandBuffers({*commands, vk::CommandBufferLevel::ePrimary, 1})[0];
    auto p = scene.p;
    unsigned groups = (p.dims.w + 7) / 8;
    // Small submissions keep long offline jobs responsive under desktop watchdogs.
    int batch = std::clamp(2097152 / int(pixels.size()), 1, 32);
    for (int first = 0; first < samples; first += batch)
    {
        p.pass.x = first;
        p.pass.y = std::min(batch, samples - first);
        cmd.reset();
        cmd.begin({vk::CommandBufferUsageFlagBits::eOneTimeSubmit});
        cmd.bindPipeline(vk::PipelineBindPoint::eCompute, *pipeline);
        cmd.bindDescriptorSets(vk::PipelineBindPoint::eCompute, *pipelineLayout, 0, set, {});
        cmd.pushConstants(*pipelineLayout, compute, 0, sizeof(p), &p);
        cmd.dispatch(groups, groups, 1);
        vk::MemoryBarrier barrier(vk::AccessFlagBits::eShaderWrite,
                                  vk::AccessFlagBits::eShaderRead | vk::AccessFlagBits::eHostRead);
        cmd.pipelineBarrier(vk::PipelineStageFlagBits::eComputeShader,
                            vk::PipelineStageFlagBits::eComputeShader | vk::PipelineStageFlagBits::eHost, {}, barrier,
                            {}, {});
        cmd.end();
        vk::SubmitInfo submit(0, nullptr, nullptr, 1, &cmd);
        queue.submit(submit);
        queue.waitIdle();
    }
    std::memcpy(pixels.data(), device->mapMemory(*image.memory, 0, image.info.range), image.info.range);
    device->unmapMemory(*image.memory);
    return gpu.getProperties().deviceName.data();
}
} // namespace voxelier
