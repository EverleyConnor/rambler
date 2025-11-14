#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Rambler.ru 邮箱管理脚本
基于IMAP协议实现批量邮箱管理和验证码提取
"""

import imaplib
import email
import re
import json
import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
import threading
from queue import Queue
import os

class RamblerEmailManager:
    """Rambler邮箱管理器"""
    
    def __init__(self, config_file: str = "config.json"):
        self.config_file = config_file
        self.config = self.load_config()
        self.setup_logging()
        self.email_queue = Queue()
        self.results = {}
        
        # IMAP服务器配置 - 支持多种邮箱类型
        self.imap_servers = {
            'rambler.ru': {'server': 'imap.rambler.ru', 'port': 993},
            'gmx.com': {'server': 'imap.gmx.net', 'port': 993},
            'gmx.de': {'server': 'imap.gmx.net', 'port': 993}
        }
    
    def get_imap_server(self, email: str) -> Tuple[str, int]:
        """根据邮箱地址获取对应的IMAP服务器配置"""
        domain = email.split('@')[1].lower()
        
        # 检查是否有匹配的服务器配置
        for key, config in self.imap_servers.items():
            if domain == key or domain.endswith('.' + key):
                return config['server'], config['port']
        
        # 默认使用rambler配置
        return self.imap_servers['rambler.ru']['server'], self.imap_servers['rambler.ru']['port']
        
    def load_config(self) -> Dict:
        """加载配置文件"""
        default_config = {
            "imap_server": "imap.rambler.ru",
            "imap_port": 993,
            "timeout": 30,
            "max_retries": 3,
            "check_interval": 5,
            "verification_patterns": [
                r'\b\d{4,8}\b',  # 4-8位数字
                r'[A-Z0-9]{4,8}',  # 4-8位字母数字
                r'验证码[：:]\s*(\d{4,8})',  # 中文验证码
                r'code[：:]\s*(\d{4,8})',  # 英文验证码
                r'verification[：:]\s*(\d{4,8})'  # 英文验证码
            ],
            "keywords": ["verification", "code", "verify", "验证", "验证码", "code"]
        }
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"配置文件加载失败，使用默认配置: {e}")
                return default_config
        else:
            # 创建默认配置文件
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, ensure_ascii=False, indent=2)
            return default_config
    
    def setup_logging(self):
        """设置日志"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('rambler_manager.log', encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def load_emails(self, email_file: str) -> List[Tuple[str, str]]:
        """加载邮箱账户信息"""
        emails = []
        try:
            with open(email_file, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and ';' in line:
                        username, password = line.split(';', 1)
                        emails.append((username.strip(), password.strip()))
            self.logger.info(f"成功加载 {len(emails)} 个邮箱账户")
            return emails
        except Exception as e:
            self.logger.error(f"加载邮箱文件失败: {e}")
            return []
    
    def connect_imap(self, username: str, password: str) -> Optional[imaplib.IMAP4_SSL]:
        """连接IMAP服务器"""
        try:
            # 获取对应的IMAP服务器配置
            imap_server, imap_port = self.get_imap_server(username)
            self.logger.info(f"使用IMAP服务器: {imap_server}:{imap_port}")
            
            mail = imaplib.IMAP4_SSL(imap_server, imap_port)
            mail.login(username, password)
            mail.select('INBOX')
            self.logger.info(f"成功连接邮箱: {username}")
            return mail
        except Exception as e:
            self.logger.error(f"连接邮箱失败 {username}: {e}")
            return None
    
    def extract_verification_code(self, email_content: str, subject: str = "") -> Optional[str]:
        """从邮件内容中提取验证码"""
        # 合并主题和内容进行搜索
        full_text = f"{subject} {email_content}"
        
        self.logger.debug(f"正在提取验证码，邮件主题: {subject[:50]}...")
        
        # 尝试各种验证码模式
        for i, pattern in enumerate(self.config["verification_patterns"]):
            matches = re.findall(pattern, full_text, re.IGNORECASE)
            if matches:
                self.logger.debug(f"模式 {i+1} 找到匹配: {matches}")
                # 返回最长的匹配结果（通常更准确）
                code = max(matches, key=len)
                if len(code) >= 4:  # 验证码至少4位
                    self.logger.debug(f"提取到验证码: {code}")
                    return code
        
        self.logger.debug("未找到有效的验证码")
        return None
    
    def get_latest_emails(self, mail: imaplib.IMAP4_SSL, count: int = 10) -> List[Dict]:
        """获取最新的邮件"""
        try:
            # 搜索所有邮件
            status, messages = mail.search(None, 'ALL')
            if status != 'OK':
                return []
            
            email_ids = messages[0].split()
            if not email_ids:
                return []
            
            all_emails = []
            
            # 获取所有邮件并解析时间
            for email_id in email_ids:
                try:
                    status, msg_data = mail.fetch(email_id, '(RFC822)')
                    if status == 'OK':
                        email_message = email.message_from_bytes(msg_data[0][1])
                        
                        # 解析邮件内容
                        subject = email_message.get('Subject', '')
                        from_addr = email_message.get('From', '')
                        date_str = email_message.get('Date', '')
                        
                        # 解析邮件时间
                        try:
                            from email.utils import parsedate_to_datetime
                            email_date = parsedate_to_datetime(date_str)
                            # 转换为naive datetime避免时区问题
                            if email_date.tzinfo is not None:
                                email_date = email_date.replace(tzinfo=None)
                        except:
                            email_date = datetime.now()
                        
                        # 获取邮件正文
                        body = ""
                        if email_message.is_multipart():
                            for part in email_message.walk():
                                if part.get_content_type() == "text/plain":
                                    body = part.get_payload(decode=True).decode('utf-8', errors='ignore')
                                    break
                        else:
                            body = email_message.get_payload(decode=True).decode('utf-8', errors='ignore')
                        
                        all_emails.append({
                            'id': email_id.decode(),
                            'subject': subject,
                            'from': from_addr,
                            'date': date_str,
                            'email_date': email_date,
                            'body': body
                        })
                except Exception as e:
                    self.logger.warning(f"解析邮件失败: {e}")
                    continue
            
            # 按时间排序，最新的在前
            all_emails.sort(key=lambda x: x.get('email_date', datetime.min), reverse=True)
            
            # 返回最新的几封邮件
            return all_emails[:count]
            
        except Exception as e:
            self.logger.error(f"获取邮件失败: {e}")
            return []
    
    def check_verification_code(self, username: str, password: str, timeout: int = 300) -> Optional[str]:
        """检查指定邮箱的验证码"""
        mail = self.connect_imap(username, password)
        if not mail:
            return None
        
        start_time = time.time()
        self.logger.info(f"开始监控邮箱 {username} 的验证码...")
        
        # 用于记录已检查过的验证码，避免重复返回
        found_codes = set()
        
        try:
            while time.time() - start_time < timeout:
                # 检查收件箱
                mail.select('INBOX')
                emails = self.get_latest_emails(mail, 5)
                
                # 调试：显示所有邮件的详细信息
                self.logger.info(f"检查到 {len(emails)} 封邮件:")
                for i, email_data in enumerate(emails):
                    email_time = email_data.get('email_date', datetime.now())
                    subject = email_data.get('subject', '')[:50]
                    self.logger.info(f"  邮件 {i+1}: {subject}... (时间: {email_time.strftime('%Y-%m-%d %H:%M:%S')})")
                
                for email_data in emails:
                    # 检查发件人是否为指定的验证码发件人
                    from_addr = email_data.get('from', '').lower()
                    if 'authentication@notification.dynamicauth.com' not in from_addr:
                        continue
                    
                    # 检查是否包含验证码关键词
                    subject = email_data.get('subject', '').lower()
                    body = email_data.get('body', '').lower()
                    
                    # 检查关键词
                    has_keyword = any(keyword.lower() in subject or keyword.lower() in body 
                                    for keyword in self.config["keywords"])
                    
                    if has_keyword:
                        # 提取验证码
                        code = self.extract_verification_code(
                            email_data.get('body', ''),
                            email_data.get('subject', '')
                        )
                        
                        if code and code not in found_codes:
                            found_codes.add(code)
                            email_time = email_data.get('email_date', datetime.now())
                            self.logger.info(f"找到新验证码: {code} (来自 {username} 收件箱, 发件人: {email_data.get('from', '')}, 邮件时间: {email_time.strftime('%Y-%m-%d %H:%M:%S')})")
                            return code
                
                # 检查垃圾邮件文件夹
                try:
                    mail.select('Spam')
                    spam_emails = self.get_latest_emails(mail, 5)
                    
                    for email_data in spam_emails:
                        # 检查发件人是否为指定的验证码发件人
                        from_addr = email_data.get('from', '').lower()
                        if 'authentication@notification.dynamicauth.com' not in from_addr:
                            continue
                        
                        # 检查是否包含验证码关键词
                        subject = email_data.get('subject', '').lower()
                        body = email_data.get('body', '').lower()
                        
                        # 检查关键词
                        has_keyword = any(keyword.lower() in subject or keyword.lower() in body 
                                        for keyword in self.config["keywords"])
                        
                        if has_keyword:
                            # 提取验证码
                            code = self.extract_verification_code(
                                email_data.get('body', ''),
                                email_data.get('subject', '')
                            )
                            
                            if code and code not in found_codes:
                                found_codes.add(code)
                                email_time = email_data.get('email_date', datetime.now())
                                self.logger.info(f"找到新验证码: {code} (来自 {username} 垃圾邮件, 发件人: {email_data.get('from', '')}, 邮件时间: {email_time.strftime('%Y-%m-%d %H:%M:%S')})")
                                return code
                        
                except Exception as e:
                    self.logger.debug(f"无法检查垃圾邮件文件夹: {e}")
                
                # 等待一段时间再检查
                time.sleep(self.config["check_interval"])
            
            self.logger.warning(f"超时未找到验证码: {username}")
            return None
            
        finally:
            try:
                mail.close()
                mail.logout()
            except:
                pass
    
    def batch_check_codes(self, email_file: str, timeout: int = 300) -> Dict[str, Optional[str]]:
        """批量检查所有邮箱的验证码"""
        emails = self.load_emails(email_file)
        if not emails:
            return {}
        
        self.logger.info(f"开始批量检查 {len(emails)} 个邮箱...")
        results = {}
        
        # 使用线程池并发处理
        def check_single_email(email_data):
            username, password = email_data
            try:
                self.logger.info(f"开始检查邮箱: {username}")
                code = self.check_verification_code(username, password, timeout)
                results[username] = code
                if code:
                    self.logger.info(f"✅ 邮箱 {username}: 找到验证码 {code}")
                else:
                    self.logger.info(f"❌ 邮箱 {username}: 未找到验证码")
            except Exception as e:
                self.logger.error(f"检查邮箱 {username} 失败: {e}")
                results[username] = None
        
        # 创建线程池
        threads = []
        for email_data in emails:
            thread = threading.Thread(target=check_single_email, args=(email_data,))
            thread.start()
            threads.append(thread)
        
        # 等待所有线程完成
        for thread in threads:
            thread.join()
        
        return results
    
    def monitor_emails(self, email_file: str, duration: int = 3600):
        """持续监控邮箱，等待验证码"""
        emails = self.load_emails(email_file)
        if not emails:
            return
        
        self.logger.info(f"开始持续监控 {len(emails)} 个邮箱，持续 {duration} 秒...")
        
        start_time = time.time()
        while time.time() - start_time < duration:
            results = self.batch_check_codes(email_file, timeout=60)
            
            # 输出结果
            for username, code in results.items():
                if code:
                    self.logger.info(f"✅ {username}: {code}")
                else:
                    self.logger.info(f"⏳ {username}: 等待中...")
            
            time.sleep(30)  # 每30秒检查一次
    
    def save_results(self, results: Dict[str, Optional[str]], filename: str = "verification_codes.json"):
        """保存验证码结果"""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        data = {
            "timestamp": timestamp,
            "results": results
        }
        
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.logger.info(f"结果已保存到 {filename}")
        except Exception as e:
            self.logger.error(f"保存结果失败: {e}")
    
    def clear_cache_and_restart(self, email_file: str, timeout: int = 300) -> Dict[str, Optional[str]]:
        """清除缓存并重新开始监控验证码"""
        self.logger.info("🔄 清除缓存，重新开始监控验证码...")
        
        # 清除可能存在的缓存文件
        cache_files = ["verification_codes.json", "rambler_manager.log"]
        for cache_file in cache_files:
            if os.path.exists(cache_file):
                try:
                    os.remove(cache_file)
                    self.logger.info(f"已清除缓存文件: {cache_file}")
                except Exception as e:
                    self.logger.warning(f"清除缓存文件失败 {cache_file}: {e}")
        
        # 重新开始监控
        return self.batch_check_codes(email_file, timeout)


def main():
    """主函数"""
    print("🚀 Rambler邮箱管理工具启动")
    print("=" * 50)
    
    # 创建管理器实例
    manager = RamblerEmailManager()
    
    # 邮箱文件路径
    email_file = "邮箱.txt"
    
    if not os.path.exists(email_file):
        print(f"❌ 邮箱文件不存在: {email_file}")
        return
    
    print("请选择操作模式:")
    print("1. 批量检查验证码 (一次性)")
    print("2. 持续监控模式 (等待验证码)")
    print("3. 测试单个邮箱连接")
    print("4. 清除缓存并重新检查验证码")
    
    choice = input("请输入选择 (1-4): ").strip()
    
    if choice == "1":
        timeout = int(input("请输入超时时间(秒，默认300): ") or "300")
        print(f"\n开始批量检查验证码，超时时间: {timeout}秒")
        results = manager.batch_check_codes(email_file, timeout)
        
        print("\n📧 验证码检查结果:")
        print("-" * 30)
        for username, code in results.items():
            status = f"✅ {code}" if code else "❌ 未找到"
            print(f"{username}: {status}")
        
        # 保存结果
        manager.save_results(results)
        
    elif choice == "2":
        duration = int(input("请输入监控时长(秒，默认3600): ") or "3600")
        print(f"\n开始持续监控，时长: {duration}秒")
        manager.monitor_emails(email_file, duration)
        
    elif choice == "3":
        emails = manager.load_emails(email_file)
        if emails:
            username, password = emails[0]
            print(f"\n测试邮箱连接: {username}")
            mail = manager.connect_imap(username, password)
            if mail:
                print("✅ 连接成功!")
                mail.close()
                mail.logout()
            else:
                print("❌ 连接失败!")
        else:
            print("❌ 没有找到邮箱账户")
    
    elif choice == "4":
        timeout = int(input("请输入超时时间(秒，默认300): ") or "300")
        print(f"\n🔄 清除缓存并重新开始监控验证码，超时时间: {timeout}秒")
        results = manager.clear_cache_and_restart(email_file, timeout)
        
        print("\n📧 验证码检查结果:")
        print("-" * 30)
        for username, code in results.items():
            status = f"✅ {code}" if code else "❌ 未找到"
            print(f"{username}: {status}")
        
        # 保存结果
        manager.save_results(results)
    
    else:
        print("❌ 无效选择")


if __name__ == "__main__":
    main()
