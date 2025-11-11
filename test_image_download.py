'''
测试 WeChatPadPro 图片下载功能

使用方法：
1. 找一条图片消息，记录下它的信息
2. 修改下面的配置参数
3. 运行: python test_image_download.py
'''

import asyncio
import aiohttp
import base64
import os
import json
from datetime import datetime

# ==================== 配置区域 ====================
# 请修改这些参数
AUTH_KEY = "673b8485-f3fb-4568-ab50-22d0a3bd4f17"  # 你的授权码
HOST = "192.168.9.131"  # WeChatPadPro 服务地址
PORT = 38849  # WeChatPadPro 服务端口

# 图片消息的参数（需要从实际消息中获取）
FROM_USER_NAME = "cxlmax"  # 发送者 wxid，例如: "wxid_xxxxx" 或群ID
TO_USER_NAME = "wxid_mauzwhg1xiwi12"    # 接收者 wxid，通常是你的 wxid
MSG_ID = 647603361           # 消息ID (msg_id，不是 new_msg_id)
IMAGE_LENGTH = 0  #
# ==================================================


async def download_image():
    """下载图片并保存（正确的分包下载逻辑）"""

    base_url = f"http://{HOST}:{PORT}"
    url = f"{base_url}/message/GetMsgBigImg"

    params = {"key": AUTH_KEY}

    print(f"正在下载图片...")
    print(f"URL: {url}")
    print("-" * 60)

    # 分包下载的参数
    chunk_size = 65536  # 每次下载 64KB
    start_pos = 0
    total_len = 0  # 首次请求为0，API会返回真实的TotalLen
    all_chunks = []  # 存储所有二进制数据块

    async with aiohttp.ClientSession() as session:
        try:
            # 循环分段下载
            while True:
                # 构造请求参数
                payload = {
                    "CompressType": 0,
                    "FromUserName": FROM_USER_NAME,
                    "MsgId": MSG_ID,
                    "Section": {
                        "DataLen": chunk_size,
                        "StartPos": start_pos
                    },
                    "ToUserName": TO_USER_NAME,
                    "TotalLen": total_len
                }

                print(f"📦 请求分包 - StartPos: {start_pos}, DataLen: {chunk_size}, TotalLen: {total_len}")

                async with session.post(url, params=params, json=payload) as response:
                    if response.status != 200:
                        print(f"❌ HTTP错误: {response.status}")
                        print(await response.text())
                        return

                    response_data = await response.json()

                    # 检查响应
                    if response_data.get("Code") != 200:
                        print(f"❌ API错误: {response_data}")
                        return

                    # 首次请求时，获取真实的 TotalLen
                    if total_len == 0:
                        total_len = response_data.get("Data", {}).get("TotalLen", 0)
                        if total_len > 0:
                            print(f"✓ 获取到图片总大小: {total_len} bytes")

                    # 获取本次返回的数据长度
                    data_len = response_data.get("Data", {}).get("DataLen", 0)
                    if data_len == 0:
                        print(f"⚠️  API返回 DataLen=0，停止下载")
                        break

                    # 提取Base64数据并解码
                    image_base64 = response_data.get("Data", {}).get("Data", {}).get("Buffer")
                    if not image_base64:
                        print(f"❌ 未找到图片数据")
                        break

                    # 解码Base64为二进制
                    chunk_bytes = base64.b64decode(image_base64)
                    all_chunks.append(chunk_bytes)
                    print(f"✓ 下载本段: {len(chunk_bytes)} bytes")

                    # 更新下一次请求的 StartPos
                    start_pos += len(chunk_bytes)

                    # 判断是否下载完成
                    if total_len > 0 and start_pos >= total_len:
                        print(f"✓ 下载完成! 总共下载: {start_pos} bytes")
                        break

            # 拼接所有二进制数据块
            image_bytes = b''.join(all_chunks)
            print(f"\n✓ 拼接完成，最终图片大小: {len(image_bytes)} bytes")

            # 分析数据
            print(f"\n{'='*60}")
            print(f"数据分析:")
            print(f"{'='*60}")

            # 检查JPEG结束标记
            jpeg_end = image_bytes.find(b'\xff\xd9')
            if jpeg_end != -1:
                print(f"✓ 找到JPEG结束标记(FF D9)位置: {jpeg_end + 2} bytes")
                if IMAGE_LENGTH > 0:
                    print(f"  XML中的length: {IMAGE_LENGTH} bytes")
            else:
                print(f"⚠️  未找到JPEG结束标记")

            print(f"{'='*60}\n")

            # 保存到文件
            now = datetime.now()
            test_dir = "./test_images"
            os.makedirs(test_dir, exist_ok=True)

            filename = f"test_{int(now.timestamp())}.jpg"
            filepath = os.path.join(test_dir, filename)

            with open(filepath, 'wb') as f:
                f.write(image_bytes)

            print(f"✓ 图片已保存: {filepath}")
            print(f"✓ 文件大小: {os.path.getsize(filepath)} bytes")

            print(f"\n{'='*60}")
            print(f"测试完成！请打开图片: {os.path.abspath(filepath)}")
            print(f"{'='*60}")

        except aiohttp.ClientConnectorError as e:
            print(f"❌ 连接失败: {e}")
            print(f"请检查 WeChatPadPro 服务是否运行在 {HOST}:{PORT}")
        except Exception as e:
            print(f"❌ 发生错误: {e}")
            import traceback
            traceback.print_exc()


async def test_with_sample_base64():
    """用一个已知的Base64数据测试解码和保存是否正常"""

    # 一个简单的1x1红色PNG图片的Base64
    sample_base64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="

    print("\n测试Base64解码和保存功能...")
    print("-" * 60)

    try:
        image_bytes = base64.b64decode(sample_base64)
        print(f"✓ 样本Base64解码成功，字节数: {len(image_bytes)}")

        test_dir = "./test_images"
        os.makedirs(test_dir, exist_ok=True)

        filepath = os.path.join(test_dir, "sample_test.png")
        with open(filepath, 'wb') as f:
            f.write(image_bytes)

        print(f"✓ 样本图片已保存: {filepath}")
        print(f"✓ 文件大小: {os.path.getsize(filepath)} bytes")
        print(f"✓ 如果这个样本图片能打开，说明保存逻辑没问题")

    except Exception as e:
        print(f"❌ 样本测试失败: {e}")


async def main():
    print("="*60)
    print("WeChatPadPro 图片下载测试工具")
    print("="*60)

    # 先测试Base64解码功能
    await test_with_sample_base64()

    print("\n")

    # 检查配置
    if not AUTH_KEY or AUTH_KEY == "your_auth_key_here":
        print("⚠️  请先配置 AUTH_KEY")
        return

    if not FROM_USER_NAME or not TO_USER_NAME or MSG_ID == 0:
        print("⚠️  请先配置图片消息参数:")
        print("   - FROM_USER_NAME: 发送者wxid")
        print("   - TO_USER_NAME: 接收者wxid")
        print("   - MSG_ID: 消息ID (msg_id)")
        print("\n💡 提示: 可以在AstrBot日志中找到这些信息")
        return

    # 下载真实图片
    await download_image()


if __name__ == "__main__":
    asyncio.run(main())
