"""Common Indian first names by conventional gender. Hand-written from general knowledge; offline, no model.

Backup for gender/names.py: used only when the electoral-roll table lacks a name or is mixed on it.
Written after reading the calls, so it includes 7 of the 10 caller names (disclosed in GENDER_REPORT.md).
First used because gender-guesser 0.4.0 (india) got only 4 of the 10 caller names in the data right.
Unisex names (Kiran, Jyoti as a male name, Gurpreet, etc.) are left out on purpose.
"""
FEMALE = set("""
aadhya aarti aditi aishwarya akanksha alka amrita ananya anita anjali ankita anu anuradha anushka aparna archana
asha avni ayesha bhavna bhawna chandni deepa deepika divya diya durga farah fatima gauri geeta gita heena hema
indira isha ishita jasmine jaya kajal kalpana kamala kavita kavya khushi kiara kirti komal lakshmi lata leela madhu
mala mamta manisha mansi maya meena meera megha mehak monika myra nandini nandita nazia neelam neha nidhi nikita
nirmala nisha padma pallavi pari payal pooja poonam prachi pratibha preeti priya priyanka radha rani rashmi rekha
renu ritu riya rohini rubina ruchi rukhsar rupali saanvi sadhana sakshi sana sangeeta sanjana sapna sarita savita
seema shabnam shalini shanti sharmila shilpa shobha shreya shruti simran sneha sonali sonia sudha sujata suman
sunita sushma swati tanvi tanya tara tripti uma usha vandana varsha vidya vijaya zara zoya
""".split())

MALE = set("""
aakash aamir aarav abhay abhishek adil aditya advait ajay ajit akash akshay alok amar amit amitabh anand anil
ankit anuj arjun arnav arun arvind ashish ashok ashwin atharv ayaan balaji bharat bhaskar chetan chirag darshan
deepak dev dhruv dinesh faisal farhan ganesh gaurav gautam girish gopal hari harish harsh hemant hitesh imran irfan
ishaan ishan jagdish jatin jay jignesh kabir kalpesh kamal karan kartik keshav kishore krishna kunal lalit madhav
mahesh manish manoj mayank mehul mohan mohit mukesh mukul naresh narendra naveen neeraj nikhil nilesh nitin om
pankaj paresh pawan pradeep prakash pranav prateek praveen prem puneet raghav rahul raj rajesh rajiv rakesh ram
ramesh ravi rayan reyansh ritesh rohan rohit sachin sahil sajid salman sameer sandeep sanjay santosh satish
shahid shankar shivam shyam siddharth sumit sunil suresh surya tanmay tarun tushar uday umesh varun vihaan vijay
vikas vikram vinay vinod vipul vishal vivek wasim yash yogesh yusuf zaid zayan
""".split())
