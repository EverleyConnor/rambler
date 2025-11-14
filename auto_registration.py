#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
自动化注册脚本
基于邮箱验证码的完整注册流程自动化
"""

import requests
import json
import time
import random
import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from rambler_manager import RamblerEmailManager

class AutoRegistration:
    """自动化注册管理器"""
    
    def __init__(self, config_file: str = "config.json"):
        self.config_file = config_file
        self.config = self.load_config()
        self.setup_logging()
        self.email_manager = RamblerEmailManager()
        
        # API配置
        self.api_base = "https://app.dynamicauth.com/api/v0/sdk/bd77cc1e-6983-483d-bfca-a456c21aa5f4"
        self.waitlist_api = "https://dpmogriknoklozswkhrt.supabase.co/functions/v1/waitlist_reg"
        
        # 代理IP池
        self.proxy_pool = self.load_proxy_pool()
        self.current_proxy = None
        
        # 线程锁，用于保护文件操作
        self.file_lock = threading.Lock()
        
    def load_config(self) -> Dict:
        """加载配置文件"""
        default_config = {
            "timeout": 30,
            "max_retries": 3,
            "request_delay": 2,
            "verification_timeout": 300,
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"配置文件加载失败，使用默认配置: {e}")
                return default_config
        else:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, ensure_ascii=False, indent=2)
            return default_config
    
    def setup_logging(self):
        """设置日志"""
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('auto_registration.log', encoding='utf-8'),
                logging.StreamHandler()
            ]
        )
        self.logger = logging.getLogger(__name__)
    
    def load_proxy_pool(self) -> List[Dict]:
        """加载代理IP池"""
        proxy_pool = []
        try:
            with open('ip.txt', 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and ':' in line:
                        parts = line.split(':')
                        if len(parts) >= 4:
                            proxy_pool.append({
                                'host': parts[0],
                                'port': parts[1],
                                'username': parts[2],
                                'password': parts[3]
                            })
            self.logger.info(f"加载了 {len(proxy_pool)} 个代理IP")
        except Exception as e:
            self.logger.error(f"加载代理IP失败: {e}")
        
        return proxy_pool
    
    def get_random_proxy(self) -> Optional[Dict]:
        """获取随机代理IP"""
        if not self.proxy_pool:
            return None
        
        proxy = random.choice(self.proxy_pool)
        self.current_proxy = proxy
        self.logger.info(f"使用代理IP: {proxy['host']}:{proxy['port']}")
        return proxy
    
    def get_proxy_dict(self, proxy: Dict) -> Dict:
        """构建代理字典"""
        if not proxy:
            return {}
        
        proxy_url = f"http://{proxy['username']}:{proxy['password']}@{proxy['host']}:{proxy['port']}"
        return {
            'http': proxy_url,
            'https': proxy_url
        }
    
    def make_request(self, method: str, url: str, **kwargs) -> requests.Response:
        """发送HTTP请求（带代理）"""
        # 获取随机代理
        proxy = self.get_random_proxy()
        proxies = self.get_proxy_dict(proxy)
        
        # 设置默认headers
        headers = kwargs.get('headers', {})
        headers.update({
            'User-Agent': self.config.get('user_agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'),
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'cross-site'
        })
        kwargs['headers'] = headers
        
        # 设置代理
        kwargs['proxies'] = proxies
        kwargs['timeout'] = self.config.get('timeout', 30)
        
        # 添加延迟，避免请求过于频繁
        delay = self.config.get('request_delay', 2)  # 减少延迟到2秒
        time.sleep(delay)
        
        try:
            response = requests.request(method, url, **kwargs)
            self.logger.info(f"请求成功: {method} {url} - 状态码: {response.status_code}")
            return response
        except Exception as e:
            self.logger.error(f"请求失败: {method} {url} - 错误: {e}")
            raise
    
    def step1_send_verification(self, email: str) -> Optional[str]:
        """步骤1: 发送验证码请求"""
        self.logger.info(f"步骤1: 发送验证码请求到 {email}")
        
        url = f"{self.api_base}/emailVerifications/create"
        payload = {"email": email}
        
        try:
            response = self.make_request('POST', url, json=payload)
            
            if response.status_code == 201:
                data = response.json()
                verification_uuid = data.get('verificationUUID')
                self.logger.info(f"验证码请求成功，UUID: {verification_uuid}")
                return verification_uuid
            elif response.status_code == 429:
                self.logger.error("请求频率限制，请等待后重试")
                return None
            elif response.status_code == 400:
                self.logger.error("请求参数错误或邮箱已被使用")
                return None
            else:
                self.logger.error(f"验证码请求失败: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            self.logger.error(f"发送验证码请求失败: {e}")
            return None
    
    def step2_get_verification_code(self, email: str, password: str) -> Optional[str]:
        """步骤2: 获取验证码"""
        self.logger.info(f"步骤2: 获取邮箱验证码 {email}")
        
        try:
            # 等待验证码邮件到达，最多等待30秒
            self.logger.info("等待验证码邮件到达...")
            max_wait_time = 30  # 减少到30秒
            check_interval = 3  # 减少检查间隔到3秒
            
            for i in range(0, max_wait_time, check_interval):
                self.logger.info(f"检查验证码邮件... ({i+check_interval}/{max_wait_time}秒)")
                
                # 使用邮箱管理器获取验证码
                code = self.email_manager.check_verification_code(
                    email, 
                    password, 
                    timeout=check_interval
                )
                
                if code:
                    self.logger.info(f"成功获取验证码: {code}")
                    return code
                
                if i < max_wait_time - check_interval:
                    time.sleep(check_interval)
            
            self.logger.warning(f"邮箱 {email} 超过30秒未收到验证码，跳过该邮箱")
            return None
                
        except Exception as e:
            self.logger.error(f"获取验证码失败: {e}")
            return None
    
    def step3_verify_email(self, verification_uuid: str, verification_code: str) -> Optional[Dict]:
        """步骤3: 验证邮箱"""
        self.logger.info(f"步骤3: 验证邮箱，UUID: {verification_uuid}, 验证码: {verification_code}")
        
        url = f"{self.api_base}/emailVerifications/signin"
        
        # 生成session公钥（这里使用固定值，实际应用中可能需要动态生成）
        session_public_key = "02a977425b07a692dd7c39ffda31dc2bb4050cf22b9a89ae476310d025f6745394"
        
        payload = {
            "verificationUUID": verification_uuid,
            "verificationToken": verification_code,
            "sessionPublicKey": session_public_key
        }
        
        try:
            # 先发送OPTIONS请求
            self.make_request('OPTIONS', url)
            
            # 设置特定的headers
            headers = {
                'Content-Type': 'application/json',
                'Accept': 'application/json',
                'Origin': 'https://app.stable.xyz',
                'Referer': 'https://app.stable.xyz/',
                'Sec-Fetch-Dest': 'empty',
                'Sec-Fetch-Mode': 'cors',
                'Sec-Fetch-Site': 'cross-site',
                'x-dyn-api-version': 'API/0.0.762',
                'x-dyn-device-fingerprint': 'e7233f540553f7bfd626092923338d17',
                'x-dyn-is-global-wallet-popup': 'false',
                'x-dyn-request-id': 'LxQitYayN3XeLsst0fE72QOY4rhqHQNGT0zxvThDBDGmACTf0n',
                'x-dyn-session-public-key': '0381e3647b5bde2dfd31dd16662a4c811f8d7d1d3e9aefe47f69c9254db37d63ed',
                'x-dyn-version': 'WalletKit/4.31.3'
            }
            
            # 再发送POST请求
            response = self.make_request('POST', url, json=payload, headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                self.logger.info("邮箱验证成功")
                self.logger.info(f"JWT Token: {data.get('jwt', '')[:100]}...")
                return data
            else:
                self.logger.error(f"邮箱验证失败: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            self.logger.error(f"验证邮箱失败: {e}")
            return None
    
    def step4_register_wallet(self, auth_data: Dict) -> Optional[Dict]:
        """步骤4: 注册钱包"""
        self.logger.info("步骤4: 注册钱包")
        
        try:
            # 从JWT token中提取钱包地址
            jwt_token = auth_data.get('jwt', '')
            user_data = auth_data.get('user', {})
            verified_credentials = user_data.get('verifiedCredentials', [])
            
            self.logger.info(f"用户数据: {user_data}")
            self.logger.info(f"验证凭据: {verified_credentials}")
            
            # 查找钱包地址
            wallet_address = None
            for credential in verified_credentials:
                if credential.get('format') == 'blockchain':
                    wallet_address = credential.get('address')
                    break
            
            if not wallet_address:
                self.logger.error("未找到钱包地址")
                return None
            
            # 设置正确的headers
            headers = {
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            }
            
            # 使用正确的payload格式 - 根据API错误，应该发送JWT token
            payload = {
                'dynamicJWT': jwt_token
            }
            
            response = self.make_request('POST', self.waitlist_api, 
                                       json=payload, 
                                       headers=headers)
            
            if response.status_code == 201:
                data = response.json()
                self.logger.info(f"钱包注册成功: {data}")
                return data
            else:
                self.logger.error(f"钱包注册失败: {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            self.logger.error(f"注册钱包失败: {e}")
            return None
    
    def check_email_registered(self, email: str) -> bool:
        """检查邮箱是否已经注册过"""
        self.logger.info(f"检查邮箱是否已注册: {email}")
        
        # 这里可以添加检查逻辑，比如查询数据库或文件
        # 暂时返回False，表示未注册
        return False
    
    def register_account(self, email: str, password: str) -> Dict:
        """完整的注册流程"""
        self.logger.info(f"开始注册账户: {email}")
        result = {
            'email': email,
            'success': False,
            'steps': {},
            'error': None
        }
        
        # 检查邮箱是否已经注册过
        if self.check_email_registered(email):
            result['error'] = "邮箱已经注册过"
            self.logger.warning(f"邮箱 {email} 已经注册过，跳过")
            return result
        
        try:
            # 步骤1: 发送验证码
            verification_uuid = self.step1_send_verification(email)
            result['steps']['step1'] = {'success': verification_uuid is not None, 'uuid': verification_uuid}
            
            if not verification_uuid:
                result['error'] = "发送验证码失败"
                return result
            
            # 步骤2: 获取验证码
            verification_code = self.step2_get_verification_code(email, password)
            result['steps']['step2'] = {'success': verification_code is not None, 'code': verification_code}
            
            if not verification_code:
                result['error'] = "获取验证码失败，跳过该邮箱"
                result['skipped'] = True
                self.logger.warning(f"跳过邮箱 {email}，继续处理下一个邮箱")
                return result
            
            # 步骤3: 验证邮箱
            auth_data = self.step3_verify_email(verification_uuid, verification_code)
            result['steps']['step3'] = {'success': auth_data is not None, 'data': auth_data}
            
            if not auth_data:
                result['error'] = "验证邮箱失败"
                return result
            
            # 步骤4: 注册钱包（可选步骤）
            wallet_data = self.step4_register_wallet(auth_data)
            result['steps']['step4'] = {'success': wallet_data is not None, 'data': wallet_data}
            
            # 只有步骤4成功才算注册成功
            if wallet_data and wallet_data.get('status') == 'registered':
                result['success'] = True
                result['wallet_address'] = wallet_data.get('wallet_address')
                result['user_no'] = wallet_data.get('user_no')
                result['registered_at'] = wallet_data.get('registered_at')
                result['jwt_token'] = auth_data.get('jwt', '')
                result['user_id'] = auth_data.get('user', {}).get('id', '')
                self.logger.info(f"注册成功: {email} - 钱包地址: {result['wallet_address']}, 用户编号: {result['user_no']}")
                
                # 注册成功后，从邮箱文件中删除该邮箱并保存成功信息
                self.remove_registered_email(email)
                self.save_successful_registration(
                    email, 
                    password, 
                    result['wallet_address'], 
                    result['user_no'], 
                    result['registered_at']
                )
            else:
                result['error'] = "钱包注册失败，未收到注册成功响应"
                self.logger.error(f"注册失败: {email} - 未收到注册成功响应")
            
        except Exception as e:
            result['error'] = str(e)
            self.logger.error(f"注册失败: {e}")
        
        return result
    
    def batch_register(self, email_file: str) -> List[Dict]:
        """批量注册"""
        emails = self.email_manager.load_emails(email_file)
        if not emails:
            self.logger.error("没有找到邮箱账户")
            return []
        
        self.logger.info(f"开始批量注册 {len(emails)} 个账户")
        results = []
        
        for i, (email, password) in enumerate(emails):
            self.logger.info(f"注册账户 {i+1}/{len(emails)}: {email}")
            result = self.register_account(email, password)
            results.append(result)
            
            # 保存结果
            self.save_results(results)
            
            # 添加延迟避免请求过于频繁，每个邮箱间隔1秒
            if i < len(emails) - 1:  # 不是最后一个邮箱
                self.logger.info("等待1秒后处理下一个邮箱...")
                time.sleep(1)
        
        return results
    
    def register_single_account_threaded(self, email: str, password: str, thread_id: int) -> Dict:
        """单线程注册账户（用于多线程）"""
        self.logger.info(f"[线程{thread_id}] 开始注册账户: {email}")
        result = self.register_account(email, password)
        result['thread_id'] = thread_id
        return result
    
    def batch_register_threaded(self, email_file: str, max_workers: int = 5) -> List[Dict]:
        """多线程批量注册"""
        emails = self.email_manager.load_emails(email_file)
        if not emails:
            self.logger.error("没有找到邮箱账户")
            return []
        
        self.logger.info(f"开始多线程批量注册 {len(emails)} 个账户，使用 {max_workers} 个线程")
        
        # 将邮箱分配给不同线程
        emails_per_thread = len(emails) // max_workers
        remainder = len(emails) % max_workers
        
        thread_emails = []
        start_idx = 0
        
        for i in range(max_workers):
            # 计算当前线程处理的邮箱数量
            current_count = emails_per_thread + (1 if i < remainder else 0)
            end_idx = start_idx + current_count
            
            if start_idx < len(emails):
                thread_emails.append(emails[start_idx:end_idx])
                self.logger.info(f"线程 {i+1} 分配 {len(emails[start_idx:end_idx])} 个邮箱")
            else:
                thread_emails.append([])
            
            start_idx = end_idx
        
        results = []
        
        # 使用线程池执行器
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 为每个线程分配邮箱
            future_to_thread = {}
            for i, thread_email_list in enumerate(thread_emails):
                if thread_email_list:  # 只处理有邮箱的线程
                    future = executor.submit(self.process_thread_emails, thread_email_list, i + 1)
                    future_to_thread[future] = i + 1
            
            # 收集结果
            for future in as_completed(future_to_thread):
                thread_id = future_to_thread[future]
                try:
                    thread_results = future.result()
                    results.extend(thread_results)
                    
                    # 保存结果
                    self.save_results(results)
                    
                    self.logger.info(f"线程 {thread_id} 完成，处理了 {len(thread_results)} 个邮箱")
                    
                except Exception as e:
                    self.logger.error(f"线程 {thread_id} 执行失败: {e}")
        
        return results
    
    def process_thread_emails(self, emails: List[Tuple[str, str]], thread_id: int) -> List[Dict]:
        """处理单个线程的邮箱列表"""
        results = []
        
        for email, password in emails:
            self.logger.info(f"[线程{thread_id}] 开始注册账户: {email}")
            result = self.register_account(email, password)
            result['thread_id'] = thread_id
            results.append(result)
            
            # 注意：remove_registered_email 和 save_successful_registration 
            # 已经在 register_account 方法中调用了，这里不需要重复调用
            
            self.logger.info(f"[线程{thread_id}] 完成注册: {email} - {'成功' if result['success'] else '失败'}")
        
        return results
    
    def remove_registered_email(self, email: str, email_file: str = "邮箱.txt"):
        """从邮箱文件中删除已注册的邮箱（线程安全）"""
        with self.file_lock:  # 使用线程锁保护文件操作
            try:
                # 读取所有邮箱
                with open(email_file, 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                
                # 过滤掉已注册的邮箱
                remaining_lines = []
                for line in lines:
                    if not line.strip().startswith(email):
                        remaining_lines.append(line)
                
                # 写回文件
                with open(email_file, 'w', encoding='utf-8') as f:
                    f.writelines(remaining_lines)
                
                self.logger.info(f"已从 {email_file} 中删除已注册邮箱: {email}")
                
            except Exception as e:
                self.logger.error(f"删除邮箱失败: {e}")
    
    def save_successful_registration(self, email: str, password: str, wallet_address: str, user_no: str, registered_at: str):
        """保存成功注册的信息到账号注册成功.txt和log目录（线程安全）"""
        with self.file_lock:  # 使用线程锁保护文件操作
            try:
                success_file = "账号注册成功.txt"
                log_dir = "log"
                current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                
                # 格式化注册时间（精确到秒）
                if registered_at:
                    try:
                        # 解析ISO格式时间
                        if 'T' in registered_at:
                            # 处理ISO格式时间
                            if registered_at.endswith('Z'):
                                # 处理UTC时间
                                dt = datetime.fromisoformat(registered_at.replace('Z', '+00:00'))
                            elif '+' in registered_at:
                                # 处理带时区的时间
                                dt = datetime.fromisoformat(registered_at)
                            else:
                                # 处理不带时区的时间
                                dt = datetime.fromisoformat(registered_at)
                            
                            # 转换为本地时间并格式化
                            formatted_time = dt.strftime("%Y-%m-%d %H:%M:%S")
                        else:
                            formatted_time = registered_at
                    except Exception as e:
                        self.logger.warning(f"时间格式化失败: {e}, 使用当前时间")
                        formatted_time = current_time
                else:
                    formatted_time = current_time
                
                # 1. 写入成功信息到txt文件
                with open(success_file, 'a', encoding='utf-8') as f:
                    f.write(f"{email},{password},注册成功,{wallet_address},{user_no},{formatted_time}\n")
                
                # 2. 创建JSON备份数据
                backup_data = {
                    "email": email,
                    "password": password,
                    "status": "注册成功",
                    "wallet_address": wallet_address,
                    "user_no": user_no,
                    "registered_at": formatted_time,
                    "backup_time": current_time,
                    "timestamp": datetime.now().isoformat()
                }
                
                # 3. 保存到log目录的JSON文件
                log_filename = f"{log_dir}/registration_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                with open(log_filename, 'w', encoding='utf-8') as f:
                    json.dump(backup_data, f, ensure_ascii=False, indent=2)
                
                # 4. 追加到总备份文件
                total_backup_file = f"{log_dir}/all_registrations.json"
                try:
                    # 读取现有数据
                    if os.path.exists(total_backup_file):
                        with open(total_backup_file, 'r', encoding='utf-8') as f:
                            all_data = json.load(f)
                    else:
                        all_data = {"registrations": []}
                    
                    # 添加新数据
                    all_data["registrations"].append(backup_data)
                    
                    # 写回文件
                    with open(total_backup_file, 'w', encoding='utf-8') as f:
                        json.dump(all_data, f, ensure_ascii=False, indent=2)
                        
                except Exception as e:
                    self.logger.warning(f"保存到总备份文件失败: {e}")
                
                self.logger.info(f"成功信息已保存到 {success_file} 和 {log_filename}")
                
            except Exception as e:
                self.logger.error(f"保存成功信息失败: {e}")
    
    def save_results(self, results: List[Dict], filename: str = "registration_results.json"):
        """保存注册结果"""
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


def main():
    """主函数"""
    print("🚀 自动化注册工具启动")
    print("=" * 50)
    
    # 创建注册管理器
    registration = AutoRegistration()
    
    # 邮箱文件路径
    email_file = "邮箱.txt"
    
    if not os.path.exists(email_file):
        print(f"❌ 邮箱文件不存在: {email_file}")
        return
    
    print("请选择操作模式:")
    print("1. 单个邮箱注册")
    print("2. 批量邮箱注册（单线程）")
    print("3. 批量邮箱注册（多线程，5线程）")
    print("4. 测试代理IP连接")
    
    choice = input("请输入选择 (1-4): ").strip()
    
    if choice == "1":
        emails = registration.email_manager.load_emails(email_file)
        if emails:
            email, password = emails[0]
            print(f"\n开始注册单个账户: {email}")
            result = registration.register_account(email, password)
            
            print("\n📧 注册结果:")
            print("-" * 30)
            if result['success']:
                print(f"✅ 注册成功!")
                print(f"钱包地址: {result.get('wallet_address', 'N/A')}")
                print(f"用户编号: {result.get('user_no', 'N/A')}")
            else:
                print(f"❌ 注册失败: {result.get('error', '未知错误')}")
        else:
            print("❌ 没有找到邮箱账户")
    
    elif choice == "2":
        print("\n开始批量注册（单线程）...")
        results = registration.batch_register(email_file)
        
        print("\n📧 批量注册结果:")
        print("-" * 30)
        success_count = sum(1 for r in results if r['success'])
        skipped_count = sum(1 for r in results if r.get('skipped', False))
        failed_count = len(results) - success_count - skipped_count
        print(f"成功: {success_count}/{len(results)}")
        print(f"跳过: {skipped_count}/{len(results)}")
        print(f"失败: {failed_count}/{len(results)}")
        
        for result in results:
            if result['success']:
                status = "✅ 成功"
            elif result.get('skipped', False):
                status = "⏭️ 跳过"
            else:
                status = "❌ 失败"
            print(f"{result['email']}: {status}")
            if not result['success'] and not result.get('skipped', False):
                print(f"  错误: {result.get('error', '未知错误')}")
            elif result.get('skipped', False):
                print(f"  原因: {result.get('error', '未知原因')}")
    
    elif choice == "3":
        print("\n开始批量注册（多线程，5线程）...")
        results = registration.batch_register_threaded(email_file, max_workers=5)
        
        print("\n📧 多线程批量注册结果:")
        print("-" * 30)
        success_count = sum(1 for r in results if r['success'])
        skipped_count = sum(1 for r in results if r.get('skipped', False))
        failed_count = len(results) - success_count - skipped_count
        print(f"成功: {success_count}/{len(results)}")
        print(f"跳过: {skipped_count}/{len(results)}")
        print(f"失败: {failed_count}/{len(results)}")
        
        for result in results:
            if result['success']:
                status = "✅ 成功"
            elif result.get('skipped', False):
                status = "⏭️ 跳过"
            else:
                status = "❌ 失败"
            thread_info = f" [线程{result.get('thread_id', '?')}]" if 'thread_id' in result else ""
            print(f"{result['email']}: {status}{thread_info}")
            if not result['success'] and not result.get('skipped', False):
                print(f"  错误: {result.get('error', '未知错误')}")
            elif result.get('skipped', False):
                print(f"  原因: {result.get('error', '未知原因')}")
    
    elif choice == "4":
        print("\n测试代理IP连接...")
        proxy = registration.get_random_proxy()
        if proxy:
            print(f"测试代理: {proxy['host']}:{proxy['port']}")
            try:
                response = registration.make_request('GET', 'https://httpbin.org/ip')
                if response.status_code == 200:
                    data = response.json()
                    print(f"✅ 代理连接成功，IP: {data.get('origin', 'N/A')}")
                else:
                    print("❌ 代理连接失败")
            except Exception as e:
                print(f"❌ 代理连接失败: {e}")
        else:
            print("❌ 没有可用的代理IP")
    
    else:
        print("❌ 无效选择")


if __name__ == "__main__":
    main()
