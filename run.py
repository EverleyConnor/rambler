#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rambler邮箱管理工具 - 快速启动脚本
"""

import os
import sys
from rambler_manager import RamblerEmailManager

def quick_start():
    """快速启动函数"""
    print("🚀 Rambler邮箱管理工具 - 快速启动")
    print("=" * 50)
    
    # 检查邮箱文件
    email_file = "邮箱.txt"
    if not os.path.exists(email_file):
        print(f"❌ 邮箱文件不存在: {email_file}")
        print("请确保邮箱文件存在并包含邮箱账户信息")
        return
    
    # 创建管理器
    manager = RamblerEmailManager()
    
    # 加载邮箱
    emails = manager.load_emails(email_file)
    if not emails:
        print("❌ 没有找到有效的邮箱账户")
        return
    
    print(f"✅ 成功加载 {len(emails)} 个邮箱账户")
    
    # 显示邮箱列表
    print("\n📧 邮箱账户列表:")
    for i, (username, _) in enumerate(emails, 1):
        print(f"  {i}. {username}")
    
    print("\n请选择操作:")
    print("1. 快速检查所有邮箱的验证码")
    print("2. 持续监控模式（推荐用于注册网站）")
    print("3. 测试邮箱连接")
    
    try:
        choice = input("\n请输入选择 (1-3): ").strip()
        
        if choice == "1":
            print("\n🔍 开始快速检查验证码...")
            results = manager.batch_check_codes(email_file, timeout=60)
            
            print("\n📋 检查结果:")
            print("-" * 40)
            found_codes = 0
            for username, code in results.items():
                if code:
                    print(f"✅ {username}: {code}")
                    found_codes += 1
                else:
                    print(f"⏳ {username}: 未找到验证码")
            
            print(f"\n📊 总结: 找到 {found_codes}/{len(emails)} 个验证码")
            
            if found_codes > 0:
                manager.save_results(results)
                print("💾 结果已保存到 verification_codes.json")
        
        elif choice == "2":
            print("\n👀 开始持续监控模式...")
            print("💡 提示: 现在可以去注册网站，程序会自动检测验证码")
            print("⏹️  按 Ctrl+C 停止监控")
            
            try:
                manager.monitor_emails(email_file, duration=3600)
            except KeyboardInterrupt:
                print("\n⏹️  监控已停止")
        
        elif choice == "3":
            print("\n🔧 测试邮箱连接...")
            for i, (username, password) in enumerate(emails, 1):
                print(f"测试 {i}/{len(emails)}: {username}")
                mail = manager.connect_imap(username, password)
                if mail:
                    print("  ✅ 连接成功")
                    mail.close()
                    mail.logout()
                else:
                    print("  ❌ 连接失败")
        
        else:
            print("❌ 无效选择")
    
    except KeyboardInterrupt:
        print("\n⏹️  操作已取消")
    except Exception as e:
        print(f"❌ 发生错误: {e}")

if __name__ == "__main__":
    quick_start()
