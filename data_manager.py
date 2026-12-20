import os
import json
import time
import shutil
from datetime import datetime

class DataManager:
    def __init__(self, data_dir='data', backup_dir='data/backups', users_file='users.json'):
        self.data_dir = data_dir
        self.backup_dir = backup_dir
        self.users_file = os.path.join(data_dir, users_file)
        
        # 创建必要的目录
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.backup_dir, exist_ok=True)
        
        # 初始化空的用户数据文件如果不存在
        if not os.path.exists(self.users_file):
            self._save_data({})
    
    def _create_backup(self):
        """创建数据备份"""
        if os.path.exists(self.users_file):
            # 创建备份文件名，包含时间戳
            backup_timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_file = os.path.join(self.backup_dir, f'users_{backup_timestamp}.json')
            
            # 复制文件到备份目录
            shutil.copy2(self.users_file, backup_file)
            
            # 只保留最近10个备份
            self._cleanup_backups()
    
    def _cleanup_backups(self):
        """清理旧备份，只保留最近10个"""
        # 获取所有备份文件，按修改时间排序
        backups = [f for f in os.listdir(self.backup_dir) if f.startswith('users_') and f.endswith('.json')]
        backups = sorted(backups, key=lambda x: os.path.getmtime(os.path.join(self.backup_dir, x)), reverse=True)
        
        # 删除多余的备份
        for backup in backups[10:]:
            os.remove(os.path.join(self.backup_dir, backup))
    
    def _load_data(self):
        """加载用户数据"""
        try:
            with open(self.users_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            # 如果文件不存在或损坏，尝试从备份恢复
            return self._restore_from_backup()
    
    def _save_data(self, data):
        """保存用户数据"""
        # 创建备份
        self._create_backup()
        
        # 保存数据
        with open(self.users_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def _restore_from_backup(self):
        """从备份恢复数据"""
        # 获取所有备份文件，按修改时间排序
        backups = [f for f in os.listdir(self.backup_dir) if f.startswith('users_') and f.endswith('.json')]
        backups = sorted(backups, key=lambda x: os.path.getmtime(os.path.join(self.backup_dir, x)), reverse=True)
        
        # 尝试从最近的备份恢复
        for backup in backups:
            backup_path = os.path.join(self.backup_dir, backup)
            try:
                with open(backup_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # 恢复成功，保存到主文件
                    self._save_data(data)
                    return data
            except (FileNotFoundError, json.JSONDecodeError):
                continue
        
        # 如果没有可用备份，返回空数据
        return {}
    
    def load_users(self):
        """加载所有用户数据"""
        return self._load_data()
    
    def save_users(self, users_data):
        """保存所有用户数据"""
        self._save_data(users_data)
    
    def get_user_by_email(self, email):
        """通过邮箱获取用户"""
        users = self._load_data()
        return users.get(email)
    
    def create_user(self, email, user_data):
        """创建新用户"""
        users = self._load_data()
        if email in users:
            return False, "邮箱已存在"
        
        users[email] = user_data
        self._save_data(users)
        return True, user_data
    
    def update_user(self, email, user_data):
        """更新用户数据"""
        users = self._load_data()
        if email not in users:
            return False, "用户不存在"
        
        users[email] = user_data
        self._save_data(users)
        return True, user_data
    
    def update_user_settings(self, email, settings):
        """更新用户设置"""
        users = self._load_data()
        if email not in users:
            return False
        
        users[email]['settings'] = settings
        self._save_data(users)
        return True
    
    def add_to_history(self, email, history_item):
        """添加阅读历史"""
        users = self._load_data()
        if email not in users:
            return False
        
        if 'reading_history' not in users[email]:
            users[email]['reading_history'] = []
        
        users[email]['reading_history'].insert(0, history_item)
        
        # 保持最多50条历史记录
        users[email]['reading_history'] = users[email]['reading_history'][:50]
        
        self._save_data(users)
        return True
    
    def get_history(self, email):
        """获取用户阅读历史"""
        users = self._load_data()
        if email in users:
            return users[email].get('reading_history', [])
        return []
    
    def add_search_history(self, email, search_item):
        """添加搜索历史"""
        users = self._load_data()
        if email not in users:
            return False
        
        if 'search_history' not in users[email]:
            users[email]['search_history'] = []
        
        users[email]['search_history'].insert(0, search_item)
        
        # 保持最多50条历史记录
        users[email]['search_history'] = users[email]['search_history'][:50]
        
        self._save_data(users)
        return True
    
    def add_chat_history(self, email, chat_item):
        """添加聊天历史"""
        users = self._load_data()
        if email not in users:
            return False
        
        if 'chat_history' not in users[email]:
            users[email]['chat_history'] = []
        
        users[email]['chat_history'].insert(0, chat_item)
        
        # 保持最多50条历史记录
        users[email]['chat_history'] = users[email]['chat_history'][:50]
        
        self._save_data(users)
        return True
    
    def add_interpretation_history(self, email, interpretation_item):
        """添加解读历史"""
        users = self._load_data()
        if email not in users:
            return False
        
        if 'interpretation_history' not in users[email]:
            users[email]['interpretation_history'] = []
        
        users[email]['interpretation_history'].insert(0, interpretation_item)
        
        # 保持最多20条历史记录
        users[email]['interpretation_history'] = users[email]['interpretation_history'][:20]
        
        self._save_data(users)
        return True
    
    def get_interpretation_history(self, email):
        """获取用户解读历史"""
        users = self._load_data()
        if email in users:
            return users[email].get('interpretation_history', [])
        return []
    
    def get_latest_interpretation(self, email):
        """获取用户最新的解读内容"""
        users = self._load_data()
        if email in users:
            history = users[email].get('interpretation_history', [])
            if history:
                return history[0]
        return None

    def get_interpretation_by_id(self, email, item_id):
        """按 id 获取单条解读历史，找不到返回 None"""
        users = self._load_data()
        if email in users:
            for item in users[email].get('interpretation_history', []):
                if str(item.get('id')) == str(item_id):
                    return item
        return None

    def clear_interpretation_history(self, email):
        """清空用户的解读历史"""
        users = self._load_data()
        if email in users:
            users[email]['interpretation_history'] = []
            self._save_data(users)
            return True
        return False
    
    def delete_user(self, email):
        """删除用户"""
        users = self._load_data()
        if email in users:
            del users[email]
            self._save_data(users)
            return True
        return False
    
    def update_user_password(self, email, new_password):
        """更新用户密码"""
        from werkzeug.security import generate_password_hash
        
        users = self._load_data()
        if email not in users:
            return False
        
        users[email]['password_hash'] = generate_password_hash(new_password)
        self._save_data(users)
        return True
    
    def get_all_users(self):
        """获取所有用户"""
        return self._load_data()
    
    def migrate_data(self, migration_func):
        """执行数据迁移"""
        users = self._load_data()
        migrated_users = migration_func(users)
        self._save_data(migrated_users)
        return True

# 创建全局数据管理器实例
data_manager = DataManager()
